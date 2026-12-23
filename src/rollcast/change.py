"""Say why a forecast changed since an earlier month.

The change is split into five causes. We go from the old forecast to the new one in five steps and
replace one part at a time, so the causes always add up to the whole change:

    size         more or less money is owed, with everything else as before
    lateness     more or fewer loans are late
    loans        the loans themselves are different, such as their rates, age or time left
    moves        loans like these now fall behind, catch up or pay off more or less often
    recoveries   more or less money comes back after a default
"""

import datetime as dt
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from rollcast.forecast import (
    ForecastError,
    Learned,
    learn,
    moving_under,
    run_scenario,
    scenario_curve,
)
from rollcast.loans import CheckedLoans
from rollcast.moves import OPEN, Numbers
from rollcast.provision import expected_loss, lifetime_steps, old_default_loss, stages
from rollcast.recovery import OldDefaults, recoveries
from rollcast.settings import Settings, status_labels
from rollcast.values import percent

CAUSES = ("size", "lateness", "loans", "moves", "recoveries")
MEASURES = ("cash", "net_loss", "provision")
# For a cause that makes the number larger, and for one that makes it smaller.
CASH_WORDS = {
    "loans": ("The payments planned now are larger", "The payments planned now are smaller"),
    "moves": (
        "Loans now pay or pay off early more often",
        "Loans now pay or pay off early less often",
    ),
    "recoveries": (
        "More money comes back from failed loans",
        "Less money comes back from failed loans",
    ),
}
LOSS_WORDS = {
    "loans": (
        "The loans are riskier than before, by their rate, age, time left or past",
        "The loans are safer than before, by their rate, age, time left or past",
    ),
    "moves": ("Loans now get worse more often", "Loans now get worse less often"),
    "recoveries": (
        "Less money comes back from failed loans",
        "More money comes back from failed loans",
    ),
}


@dataclass(frozen=True)
class Flows:
    """Each measure for the loans of each open status, and for loans that failed before."""

    by_status: dict[str, Numbers]
    old: dict[str, float]

    def total(self, name: str) -> float:
        return float(self.by_status[name].sum()) + self.old[name]


def _nobody() -> OldDefaults:
    none = np.zeros(0)
    return OldDefaults(none, none, none, none)


def _only(learned: Learned, place: int) -> Learned:
    """The same forecast parts, with only the open loans of one status."""
    here = learned.open_loans["place"].to_numpy() == place
    by_loan = learned.by_loan
    if by_loan is not None:
        by_loan = replace(by_loan, loan=by_loan.loan[here], kind=by_loan.kind[here])
    return replace(
        learned,
        open_loans=learned.open_loans.filter(here),
        book=learned.book.only(here),
        by_loan=by_loan,
        old=_nobody(),
    )


def flows(learned: Learned, settings: Settings) -> Flows:
    """Cash and net loss of the base scenario, and the weighted provision."""
    steps, base = settings["steps"], settings["scenarios"][0]
    result = {name: np.zeros(OPEN) for name in MEASURES}
    for place in range(OPEN):
        mine = _only(learned, place)
        if not mine.open_loans.height:
            continue
        totals, back = run_scenario(mine, base, settings, steps)
        came, lost = sum(back), sum(totals.defaults)
        result["cash"][place] = sum(totals.principal) + sum(totals.interest) + came
        result["net_loss"][place] = lost - came
    late = learned.open_loans["place"].to_numpy()
    days = learned.open_loans["days_late"].to_numpy().astype(np.float64)
    ifrs = settings["provision"]["style"] == "ifrs9"
    stage = stages(days, settings) if ifrs else np.zeros(len(days))
    discount = settings["provision"]["discount"] == "loan_rate"
    old_loss = 0.0
    for scenario in settings["scenarios"]:
        curve = scenario_curve(learned.recovery.curve, scenario)
        moving = moving_under(learned, scenario, settings, lifetime_steps(learned.book, settings))
        loss = expected_loss(learned.book, moving, learned.moves.payments, curve, settings, stage)
        np.add.at(result["provision"], late, scenario["weight"] * loss)
        old_loss += scenario["weight"] * old_default_loss(learned.old, curve, discount)
    curve = scenario_curve(learned.recovery.curve, base)
    came = sum(recoveries(curve, [0.0] * steps, learned.old))
    return Flows(result, {"cash": came, "net_loss": -came, "provision": old_loss})


def _with_old_moves(old: Learned, new: Learned) -> Learned:
    """The new loans, if they moved and paid like the loans of the earlier month."""
    by_loan = new.by_loan
    if by_loan is not None and old.by_loan is not None:
        by_loan = replace(by_loan, add=old.by_loan.add)
    return replace(new, moves=old.moves, by_loan=by_loan, recovery=old.recovery, old=old.old)


def explain_change(new: CheckedLoans, old: CheckedLoans) -> dict[str, Any]:
    """The change of each measure, with its causes. The largest cause comes first."""
    if new.loans is None or old.loans is None or not new.report_date or not old.report_date:
        raise ForecastError("A loan file has a problem that must be fixed first.")
    if old.report_date >= new.report_date:
        raise ForecastError("The earlier file must have an earlier report date.")
    settings = new.settings
    own = new.own_model
    before, after = learn(old.loans, settings, own), learn(new.loans, settings, own)
    if not before.open_loans.height or not after.open_loans.height:
        raise ForecastError("There are no open loans on one of the two dates.")
    first, last = flows(before, settings), flows(after, settings)
    same_moves = _with_old_moves(before, after)
    middle = flows(same_moves, settings)
    moved = flows(replace(after, recovery=before.recovery, old=before.old), settings)
    owed = [_owed(learned) for learned in (before, after)]
    labels = [label.replace("On time", "on time") for label in status_labels(settings).values()]
    changes = []
    for name in MEASURES:
        was = first.by_status[name]
        grown = owed[1].sum() / owed[0].sum()
        # What each 1 owed gave before. A group that was empty gives what it gives now.
        rate = np.where(owed[0] > 0, was, middle.by_status[name]) / np.maximum(
            np.where(owed[0] > 0, owed[0], owed[1]), 1e-9
        )
        points = [
            first.total(name),
            float(was.sum() * grown) + first.old[name],
            float((rate * owed[1]).sum()) + first.old[name],
            middle.total(name),
            moved.total(name),
            last.total(name),
        ]
        amounts = {cause: points[i + 1] - points[i] for i, cause in enumerate(CAUSES)}
        changes.append(
            {
                "measure": name,
                "before": points[0],
                "now": points[-1],
                "causes": [
                    {
                        "id": cause,
                        "amount": amount,
                        "text": _text(name, cause, amount, owed, rate, labels),
                    }
                    # In whole cents: a rounding error is never a cause and never decides the order.
                    for cause, amount in sorted(
                        amounts.items(), key=lambda item: -round(abs(item[1]), 2)
                    )
                    if round(abs(amount), 2) > 0
                ],
            }
        )
    return {
        "from": old.report_date.isoformat(),
        "to": new.report_date.isoformat(),
        "time_step": settings["time_step"],
        "steps": settings["steps"],
        "changes": changes,
    }


def explain_last_step(checked: CheckedLoans) -> dict[str, Any]:
    """Compare the newest snapshot of a file with the one before it."""
    if checked.loans is None:
        raise ForecastError("The loan file has a problem that must be fixed first.")
    dates: list[dt.date] = (
        checked.loans.filter(checked.loans["period"] < 0)["snapshot_date"].unique().sort().to_list()
    )
    if not dates:
        raise ForecastError("The file has only one snapshot, so there is nothing to compare.")
    return explain_change(checked, checked.as_of(dates[-1]))


def _owed(learned: Learned) -> Numbers:
    owed = np.zeros(OPEN)
    np.add.at(owed, learned.open_loans["place"].to_numpy(), learned.book.balance)
    return owed


def _text(
    measure: str, cause: str, amount: float, owed: list[Numbers], rate: Numbers, labels: list[str]
) -> str:
    was, now = owed
    if cause == "size":
        grown = float(now.sum() / was.sum()) - 1
        word, sign = ("Less", "-") if grown < 0 else ("More", "+")
        return f"{word} money is owed by open loans ({sign}{percent(abs(grown), 1)})."
    if cause == "lateness":
        # The group that did the most to change the number.
        before, after = was / was.sum(), now / now.sum()
        effect = (after - before) * (rate - float(rate @ before))
        # Rounded, so that two groups with the same effect give the same answer everywhere.
        group = int(np.argmax(np.round(effect * (1 if amount >= 0 else -1), 12)))
        return (
            f"Of the money owed, {percent(float(after[group]), 1)} is {labels[group]}. "
            f"It was {percent(float(before[group]), 1)}."
        )
    words = CASH_WORDS if measure == "cash" else LOSS_WORDS
    return f"{words[cause][amount < 0]}."
