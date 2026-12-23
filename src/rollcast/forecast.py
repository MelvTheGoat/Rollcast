"""Make a full forecast from checked loans: cash, losses, provision and late loans."""

import datetime as dt
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import polars as pl

from rollcast import __version__, spec
from rollcast.built_in import (
    OWN,
    BuiltIn,
    LoanMoves,
    choose,
    fit,
    is_same_kind,
    loan_facts,
)
from rollcast.economy import scenario_moves, scenario_pushes
from rollcast.loans import CheckedLoans
from rollcast.moves import (
    DEFAULT,
    OPEN,
    STEPS_IN_YEAR,
    Moves,
    Moving,
    Numbers,
    add_next_values,
    is_last_payment,
    learn_moves,
    status_numbers,
)
from rollcast.project import Book, Totals, project
from rollcast.provision import expected_loss, lifetime_steps, old_default_loss, stages
from rollcast.ranges import Range, past_range
from rollcast.reasons import causes
from rollcast.recovery import OldDefaults, Recovery, learn_recovery, old_defaults, recoveries
from rollcast.result import Result
from rollcast.settings import Settings, status_labels
from rollcast.values import percent, whole

HIDDEN = 3
REASONS = 3  # shown for each late loan


class ForecastError(ValueError):
    """A forecast cannot be made. The message says what is missing."""


@dataclass(frozen=True)
class Learned:
    """Everything the engine needs: the open loans, the moves and the recoveries."""

    open_loans: pl.DataFrame
    book: Book
    moves: Moves
    recovery: Recovery
    old: OldDefaults
    built_in: BuiltIn | None = None
    by_loan: LoanMoves | None = None
    facts: pl.DataFrame | None = None


def learn(loans: pl.DataFrame, settings: Settings, own: BuiltIn | None = None) -> Learned:
    """Learn from all rows and take the open loans of the last step."""
    a_year = STEPS_IN_YEAR[settings["time_step"]]
    today = loans.filter((pl.col("period") == 0) & (pl.col("balance") > 0)).sort("loan_id")
    open_loans = today.with_columns(status_numbers().alias("place")).filter(pl.col("place") < OPEN)

    def values(column: str) -> Numbers:
        return open_loans[column].to_numpy().astype(np.float64)

    book = Book(
        values("balance"),
        values("interest_rate") / a_year,
        values("scheduled_payment"),
        values("steps_left"),
        values("place"),
    )
    model = choose(settings, open_loans, own) if open_loans.height else None
    rows = add_next_values(loans)
    by_loan, facts, curve = None, None, None
    if model is None:
        moves = learn_moves(rows, settings)
    else:
        steps = max(settings["steps"], lifetime_steps(book, settings))
        moves, by_loan, facts = learn_with_model(model, rows, open_loans, settings, steps)
        same = is_same_kind(model, open_loans) and len(model.recovery) > 0
        curve = model.recovery if same else None
    return Learned(
        open_loans,
        book,
        moves,
        learn_recovery(loans, settings, curve),
        old_defaults(loans, a_year),
        model,
        by_loan,
        facts,
    )


def learn_with_model(
    model: BuiltIn, rows: pl.DataFrame, open_loans: pl.DataFrame, settings: Settings, steps: int
) -> tuple[Moves, LoanMoves, pl.DataFrame]:
    """Fit the built-in model to the moves in the file. Also return the facts it used."""
    engine = spec.load("engine")
    own = learn_moves(rows, settings, model.payments)
    facts = loan_facts(rows).with_columns(status_numbers("next_status").alias("to"))
    today = facts.filter(
        (pl.col("period") == 0) & pl.col("loan_id").is_in(open_loans["loan_id"].implode())
    )
    moved = facts.filter(
        (pl.col("period") >= -engine["built_in_months"])
        & (pl.col("place") < OPEN)
        & pl.col("to").is_not_null()
        & ~is_last_payment(STEPS_IN_YEAR["month"])
    )
    by_loan = fit(model, today, moved, steps)
    weights = own.counted + engine["built_in_weight"]
    chance = by_loan.average(today["place"].to_numpy())
    own_weight = float(own.counted.sum() / weights.sum())
    moves = replace(own, chance=chance, weights=weights, own_weight=own_weight)
    return moves, by_loan, today


def make_forecast(checked: CheckedLoans) -> Result:
    """Turn checked loans into a result in the shared format."""
    loans, settings = checked.loans, checked.settings
    if loans is None or checked.report_date is None:
        raise ForecastError("The loan file has a problem that must be fixed first.")
    if checked.snapshots < 3 and settings["typed_moves"] is None and not choose(settings, loans):
        raise ForecastError(
            "The file has fewer than three snapshots, so there is nothing to learn from. "
            "Add more history, or type in your own chances to move."
        )
    learned = learn(loans, settings, checked.own_model)
    dates = step_dates(checked.report_date, settings["steps"], settings["time_step"])
    likely = past_range(
        learned.book,
        learned.moves,
        learned.recovery.curve,
        settings["steps"],
        settings["range"],
        STEPS_IN_YEAR[settings["time_step"]],
    )
    backtest, backtest_note = make_backtest(checked)
    result: Result = {
        "version": 1,
        "rollcast_version": __version__,
        "book": {
            "report_date": checked.report_date.isoformat(),
            "time_step": settings["time_step"],
            "currency": _first(loans["currency"]),
            "loans": learned.open_loans.height,
            "balance": float(learned.book.balance.sum()),
            "default_balance": float(learned.old.balance.sum()),
            "snapshots": checked.snapshots,
        },
        "case": checked.case,
        "warnings": _warnings(checked, learned, likely, backtest_note),
        "problems": [problem.as_dict() for problem in checked.problems],
        "settings": settings,
        "moves": {
            "statuses": list(spec.statuses()),
            "chance": [*learned.moves.chance.tolist(), *np.eye(7)[OPEN:].tolist()],
            "seen": learned.moves.seen.tolist(),
            "own_weight": learned.moves.own_weight,
            "built_in": learned.built_in.id if learned.built_in else None,
        },
        "scenarios": [
            {"id": s["id"], "steps": _steps(learned, s, settings, dates, likely)}
            for s in settings["scenarios"]
        ],
        "provision": _provision(learned, settings),
        "backtest": backtest,
        "late_loans": _late_loans(learned, settings),
    }
    return result


def step_dates(start: dt.date, steps: int, time_step: str) -> list[dt.date]:
    """The last day of each step: month ends, or every seventh day."""
    if time_step == "week":
        return [start + dt.timedelta(days=7 * n) for n in range(1, steps + 1)]
    months = [start.year * 12 + start.month + n for n in range(1, steps + 1)]
    return [dt.date(m // 12, m % 12 + 1, 1) - dt.timedelta(days=1) for m in months]


def moving_under(learned: Learned, scenario: Settings, settings: Settings, steps: int) -> Moving:
    """The moves at each step of a scenario, for each loan if there is a built-in model."""
    moves = learned.moves
    if learned.by_loan is None:
        return scenario_moves(moves.chance, moves.weights, scenario, settings, steps)
    pushes = scenario_pushes(moves.chance, scenario, settings, steps)
    return learned.by_loan.in_economy(pushes, scenario["early_payoff_change"])


def run_scenario(
    learned: Learned, scenario: Settings, settings: Settings, steps: int
) -> tuple[Totals, list[float]]:
    """Project the book under one scenario. Return the totals and the recoveries."""
    moves = learned.moves
    moving = moving_under(learned, scenario, settings, steps)
    totals = project(learned.book, moving, moves.payments)
    curve = scenario_curve(learned.recovery.curve, scenario)
    return totals, recoveries(curve, totals.defaults, learned.old)


def scenario_curve(curve: Numbers, scenario: Settings) -> Numbers:
    """The recovery curve under a scenario. It never adds up to more than 1."""
    changed = curve * (1 + scenario["recovery_change"])
    return np.asarray(changed / max(1.0, float(changed.sum())))


def _steps(
    learned: Learned,
    scenario: Settings,
    settings: Settings,
    dates: list[dt.date],
    likely: Range | None,
) -> list[dict[str, Any]]:
    totals, back = run_scenario(learned, scenario, settings, len(dates))
    result = []
    for t, date in enumerate(dates):
        failed = totals.defaults[t]
        values = {
            "cash": totals.principal[t] + totals.interest[t] + back[t],
            "recoveries": back[t],
            "defaults": failed,
            "net_loss": failed - back[t],
        }
        amounts = {}
        for name, value in values.items():
            low, high = likely.around(name, t, values) if likely else (None, None)
            amounts[name] = {"value": value, "low": low, "high": high}
        result.append(
            {
                "date": date.isoformat(),
                "cash": amounts["cash"],
                "principal": totals.principal[t],
                "interest": totals.interest[t],
                "recoveries": amounts["recoveries"],
                "defaults": amounts["defaults"],
                "default_count": totals.default_count[t],
                "net_loss": amounts["net_loss"],
                "balance": totals.balance[t],
            }
        )
    return result


def _provision(learned: Learned, settings: Settings) -> dict[str, Any]:
    """The provision, with the scenarios weighted."""
    book, moves = learned.book, learned.moves
    days = learned.open_loans["days_late"].to_numpy().astype(np.float64)
    ifrs = settings["provision"]["style"] == "ifrs9"
    stage = stages(days, settings) if ifrs else np.zeros(len(days))
    discount = settings["provision"]["discount"] == "loan_rate"
    steps = lifetime_steps(book, settings)
    loss, by_scenario, old_total = np.zeros(len(days)), [], 0.0
    for scenario in settings["scenarios"]:
        moving = moving_under(learned, scenario, settings, steps)
        curve = scenario_curve(learned.recovery.curve, scenario)
        mine = expected_loss(book, moving, moves.payments, curve, settings, stage)
        old = old_default_loss(learned.old, curve, discount)
        by_scenario.append({"id": scenario["id"], "provision": float(mine.sum()) + old})
        loss += scenario["weight"] * mine
        old_total += scenario["weight"] * old
    old_count = int((learned.old.balance > 0).sum())
    old_balance = float(learned.old.balance.sum())
    groups = []
    for number, name in ((1, "stage_1"), (2, "stage_2"), (3, "stage_3")) if ifrs else ((0, "all"),):
        here = stage == number
        last = name in ("stage_3", "all")
        groups.append(
            {
                "id": name,
                "loans": int(here.sum()) + (old_count if last else 0),
                "balance": float(book.balance[here].sum()) + (old_balance if last else 0.0),
                "provision": float(loss[here].sum()) + (old_total if last else 0.0),
            }
        )
    return {
        "style": settings["provision"]["style"],
        "total": float(loss.sum()) + old_total,
        "groups": groups,
        "by_scenario": by_scenario,
    }


def failure_chance(chance: Numbers, steps: int) -> Numbers:
    """The chance that a loan in each open status ever defaults. The last value is default."""
    value = np.zeros(OPEN + 1)
    value[DEFAULT] = 1.0
    for _ in range(steps):
        value[:OPEN] = chance[:, : OPEN + 1] @ value
    return value


def _late_loans(learned: Learned, settings: Settings) -> list[dict[str, Any]]:
    """Late loans, with most money at risk in the next step first."""
    chance, labels = learned.moves.chance, status_labels(settings)
    fails = failure_chance(chance, lifetime_steps(learned.book, settings))
    # If everything comes back, a tiny rounding error must not decide the order.
    lost = 1 - float(learned.recovery.curve.sum())
    lost = lost if lost > 1e-12 else 0.0
    places = learned.open_loans["place"].to_list()
    late_rows = [row for row, place in enumerate(places) if place > 0]
    late = learned.open_loans[late_rows]
    owed_late = float(late["balance"].sum())
    step = "month" if settings["time_step"] == "month" else "week"
    found: list[list[str]] = [[] for _ in late_rows]
    each = None
    if learned.built_in and learned.by_loan and learned.facts is not None and late_rows:
        calm = learned.by_loan.in_economy(np.zeros(1), 0.0)
        each = calm.at(1, np.array(late_rows))
        found = causes(learned.built_in, learned.by_loan, learned.facts, late_rows)
    result = []
    for number, (loan_id, days, balance, place) in enumerate(
        late.select("loan_id", "days_late", "balance", "place").iter_rows()
    ):
        worse = slice(place + 1, OPEN + 1)
        mine = chance[place] if each is None else each[number, place]
        at_risk = balance * lost * float(mine[worse] @ fails[worse])
        falls = float(chance[place, worse].sum())
        result.append(
            {
                "loan_id": loan_id,
                "days_late": days,
                "balance": balance,
                "at_risk": at_risk,
                "reasons": [
                    f"It is {whole(days)} days late.",
                    *found[number],
                    f"Of loans {labels[spec.statuses()[place]]}, about {percent(falls)} "
                    f"get worse in the next {step}.",
                    f"It holds {percent(balance / owed_late, 1)} "
                    "of all the money owed by late loans.",
                ][:REASONS],
            }
        )
    return sorted(result, key=lambda loan: (-loan["at_risk"], loan["loan_id"]))


def _warnings(
    checked: CheckedLoans, learned: Learned, likely: Range | None, backtest_note: str | None
) -> list[str]:
    engine, moves, model = spec.load("engine"), learned.moves, learned.built_in
    settings = checked.settings
    labels = status_labels(settings)
    warnings = []
    if checked.snapshots < 3:
        source = "the chances you typed in"
        if model:
            source = f"{'your own' if model.id == OWN else 'the built-in'} model, {model.name}"
        warnings.append(f"This result uses only {source}. It has not been tested on your loans.")
    else:
        few = [
            labels[spec.statuses()[i]]
            for i in range(OPEN)
            if moves.counted[i] < engine["few_moves"]
        ]
        if few:
            so = "come mostly from the built-in model" if model else "are weak"
            warnings.append(
                f"Fewer than {engine['few_moves']} moves were seen for these groups, so their "
                f"chances {so}: {', '.join(few)}."
            )
    if model and model.id != OWN and not is_same_kind(model, learned.open_loans):
        warnings.append(
            f"The built-in model learned from {model.learned_from}. If your loans are of another "
            "kind, trust your own history more than the model."
        )
    typed = settings["recovery"]["share"] is not None
    if not typed and not learned.recovery.learned:
        warnings.append(
            "The file does not show any money coming back after a default. We count nothing back. "
            "Type in a recovery share if you know it."
        )
    elif not typed and learned.recovery.defaults_seen < engine["few_defaults"]:
        warnings.append(
            f"Recoveries were learned from only {learned.recovery.defaults_seen} defaults, "
            "so they are weak."
        )
    if likely is None:
        warnings.append("There is not enough history to show a likely range.")
    if backtest_note:
        warnings.append(backtest_note)
    return warnings


# The test on the user's own past


def make_backtest(checked: CheckedLoans) -> tuple[dict[str, Any] | None, str | None]:
    """Hide the last three steps, forecast them and compare. Also try a simple method."""
    loans, settings = checked.loans, checked.settings
    if loans is None or checked.report_date is None or not checked.can_test_itself:
        return None, "There is not enough history for a test on your past. It needs six snapshots."
    own = checked.own_model
    periods = set(loans["period"].unique())
    if not set(range(-2 * HIDDEN + 1, 1)) <= periods:
        return None, "A recent month or week is missing, so the test on your past was skipped."
    day_of = dict(loans.group_by("period").agg(pl.col("snapshot_date").max()).iter_rows())
    if own and own.trained_to > day_of[-HIDDEN].isoformat()[:7]:
        return None, (
            "Your own model has already seen these months, so a test on them would look too good. "
            "Its file holds the test that was made before it was trained."
        )
    past = checked.as_of(day_of[-HIDDEN]).loans
    if past is None:
        return None, "The older rows could not be read on their own, so the test was skipped."
    learned = learn(past, settings, own)
    calm = {
        "id": "base",
        "unemployment_change": 0.0,
        "recovery_change": 0.0,
        "early_payoff_change": 0.0,
    }
    totals, back = run_scenario(learned, calm, settings, HIDDEN)
    a_year = STEPS_IN_YEAR[settings["time_step"]]
    known = past.filter(pl.col("period") == 0)["loan_id"]
    actual = [actual_flows(loans, known, period, a_year) for period in range(-HIDDEN + 1, 1)]
    before = [
        actual_flows(loans, None, period, a_year) for period in range(-2 * HIDDEN + 1, -HIDDEN + 1)
    ]
    # With exactly six snapshots, the first of these three steps has no opening balance.
    usable = [flow for flow in before if flow["opening"]]
    simple = {
        name: sum(flow[name] / flow["opening"] for flow in usable) / max(1, len(usable))
        for name in ("cash", "defaults", "net_loss")
    }
    owed = float(learned.book.balance.sum())
    rows = []
    for t in range(HIDDEN):
        forecast = {
            "cash": totals.principal[t] + totals.interest[t] + back[t],
            "defaults": totals.defaults[t],
            "net_loss": totals.defaults[t] - back[t],
        }
        for name, value in forecast.items():
            rows.append(
                {
                    "date": day_of[t - HIDDEN + 1].isoformat(),
                    "measure": name,
                    "forecast": value,
                    "actual": actual[t][name],
                    "simple_method": simple[name] * owed,
                }
            )
    return {"hidden_steps": HIDDEN, "rows": rows}, None


def actual_flows(
    loans: pl.DataFrame, known: pl.Series | None, period: int, a_year: float
) -> dict[str, float]:
    """What really happened in one step to the loans that were there one step before."""
    if known is not None:
        loans = loans.filter(pl.col("loan_id").is_in(known.implode()))
    was = loans.filter(pl.col("period") == period - 1).select(
        "loan_id",
        (pl.col("balance") * pl.col("interest_rate") / a_year).alias("interest"),
        pl.col("balance").alias("before"),
        pl.col("status").alias("was"),
        pl.col("next_status").alias("to"),
    )
    now = loans.filter(pl.col("period") == period).select(
        "loan_id", "status", "balance", "amount_paid", "charged_off_amount", "recovered_amount"
    )
    rows = was.join(now, on="loan_id", how="left")
    # Many lenders list a failed loan only in months when money comes in, so there may be no row
    # one step before.
    had_failed = now.join(was, on="loan_id", how="left").select(
        "recovered_amount",
        pl.when(pl.col("was").fill_null(pl.col("status")) == "default").then("amount_paid"),
    )
    has_paid = bool(loans["amount_paid"].is_not_null().any())
    is_open = ~pl.col("was").is_in(["default", "paid_off"])
    left = pl.col("balance").is_null()
    drop = pl.col("before") - pl.col("balance").fill_null(0)
    from_balance = (
        pl.when(pl.col("to") == "default")
        .then(0.0)
        .when(drop > 0)
        .then(drop + pl.col("interest"))
        .otherwise(0.0)
    )
    paid = (
        pl.when(left | (not has_paid))
        .then(from_balance)
        .otherwise(pl.col("amount_paid").fill_null(0))
    )
    failed = (
        pl.when(pl.col("charged_off_amount") > 0).then("charged_off_amount").otherwise("before")
    )
    money = rows.select(
        paid.filter(is_open).sum().alias("cash"),
        failed.filter(is_open & (pl.col("to") == "default")).sum().alias("defaults"),
        pl.col("before").filter(is_open).sum().alias("opening"),
    ).row(0, named=True)
    back = float(sum(had_failed.select(pl.all().sum()).row(0)))
    failed_money = float(money["defaults"] or 0)
    return {
        "cash": float(money["cash"] or 0) + back,
        "defaults": failed_money,
        "net_loss": failed_money - back,
        "opening": float(money["opening"] or 0),
    }


def _first(values: pl.Series) -> str | None:
    known = values.drop_nulls()
    return str(known[0]).upper() if known.len() else None
