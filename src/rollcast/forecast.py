"""Make a full forecast from checked loans: cash, losses, provision and late loans."""

import datetime as dt
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl

from rollcast import __version__, spec
from rollcast.economy import scenario_moves
from rollcast.loans import CheckedLoans
from rollcast.moves import (
    DEFAULT,
    OPEN,
    STEPS_IN_YEAR,
    Moves,
    Numbers,
    add_next_values,
    learn_moves,
    status_numbers,
)
from rollcast.project import Book, Totals, project
from rollcast.provision import expected_loss, lifetime_steps, old_default_loss, stages
from rollcast.ranges import Range, past_range
from rollcast.recovery import OldDefaults, Recovery, learn_recovery, old_defaults, recoveries
from rollcast.result import Result
from rollcast.settings import Settings, status_labels

HIDDEN = 3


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


def learn(loans: pl.DataFrame, settings: Settings) -> Learned:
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
    return Learned(
        open_loans,
        book,
        learn_moves(add_next_values(loans), settings),
        learn_recovery(loans, settings),
        old_defaults(loans, a_year),
    )


def make_forecast(checked: CheckedLoans) -> Result:
    """Turn checked loans into a result in the shared format."""
    loans, settings = checked.loans, checked.settings
    if loans is None or checked.report_date is None:
        raise ForecastError("The loan file has a problem that must be fixed first.")
    if checked.snapshots < 3 and settings["typed_moves"] is None:
        raise ForecastError(
            "The file has fewer than three snapshots, so there is nothing to learn from. "
            "Add more history, or type in your own chances to move."
        )
    learned = learn(loans, settings)
    dates = step_dates(checked.report_date, settings["steps"], settings["time_step"])
    likely = past_range(
        learned.book,
        learned.moves,
        learned.recovery.curve,
        settings["steps"],
        settings["range"],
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


def run_scenario(
    learned: Learned, scenario: Settings, settings: Settings, steps: int
) -> tuple[Totals, list[float]]:
    """Project the book under one scenario. Return the totals and the recoveries."""
    moves = learned.moves
    tables = scenario_moves(moves.chance, moves.weights, scenario, settings, steps)
    totals = project(learned.book, tables, moves.payments)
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
            low, high = likely.around(name, t, value) if likely else (None, None)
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
        tables = scenario_moves(moves.chance, moves.weights, scenario, settings, steps)
        curve = scenario_curve(learned.recovery.curve, scenario)
        each = expected_loss(book, tables, moves.payments, curve, settings)
        mine = np.where(stage == 1, each.early, each.lifetime)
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


def percent(share: float, places: int = 0) -> str:
    """Write a share as a percent. Halves go up, the same as in the browser."""
    scale = 10**places
    return f"{math.floor(share * 100 * scale + 0.5) / scale:.{places}f}%"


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
    late = learned.open_loans.filter(pl.col("place") > 0)
    owed_late = float(late["balance"].sum())
    step = "month" if settings["time_step"] == "month" else "week"
    result = []
    for loan_id, days, balance, place in late.select(
        "loan_id", "days_late", "balance", "place"
    ).iter_rows():
        worse = slice(place + 1, OPEN + 1)
        at_risk = balance * lost * float(chance[place, worse] @ fails[worse])
        falls = float(chance[place, worse].sum())
        result.append(
            {
                "loan_id": loan_id,
                "days_late": days,
                "balance": balance,
                "at_risk": at_risk,
                "reasons": [
                    f"It is {math.floor(days + 0.5)} days late.",
                    f"Of loans {labels[spec.statuses()[place]]}, about {percent(falls)} "
                    f"get worse in the next {step}.",
                    f"It holds {percent(balance / owed_late, 1)} "
                    "of all the money owed by late loans.",
                ],
            }
        )
    return sorted(result, key=lambda loan: (-loan["at_risk"], loan["loan_id"]))


def _warnings(
    checked: CheckedLoans, learned: Learned, likely: Range | None, backtest_note: str | None
) -> list[str]:
    engine, moves = spec.load("engine"), learned.moves
    settings = checked.settings
    labels = status_labels(settings)
    warnings = []
    if checked.snapshots < 3:
        warnings.append(
            "This result uses only the chances you typed in. It has not been tested on your loans."
        )
    else:
        counted = moves.weights - (
            engine["typed_weight"] if settings["typed_moves"] else engine["starter_weight"]
        )
        few = [labels[spec.statuses()[i]] for i in range(OPEN) if counted[i] < engine["few_moves"]]
        if few:
            warnings.append(
                f"Fewer than {engine['few_moves']} moves were seen for these groups, so their "
                f"chances are weak: {', '.join(few)}."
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
    periods = set(loans["period"].unique())
    if not set(range(-2 * HIDDEN + 1, 1)) <= periods:
        return None, "A recent month or week is missing, so the test on your past was skipped."
    day_of = dict(loans.group_by("period").agg(pl.col("snapshot_date").max()).iter_rows())
    past = checked.as_of(day_of[-HIDDEN]).loans
    if past is None:
        return None, "The older rows could not be read on their own, so the test was skipped."
    learned = learn(past, settings)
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
        "loan_id", "balance", "amount_paid", "charged_off_amount", "recovered_amount"
    )
    rows = was.join(now, on="loan_id", how="left")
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
        (
            pl.col("recovered_amount").fill_null(0).sum()
            + pl.col("amount_paid").fill_null(0).filter(pl.col("was") == "default").sum()
        ).alias("back"),
    ).row(0, named=True)
    back = float(money["back"] or 0)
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
