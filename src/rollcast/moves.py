"""Learn from history how loans move between statuses, and how much they pay as they move.

A table of moves has one row for each open status and one column for each status after one step.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.typing import NDArray

from rollcast import spec
from rollcast.settings import Settings

Numbers = NDArray[np.float64]
OPEN = 5
DEFAULT = 5
PAID_OFF = 6
STEPS_IN_YEAR = {"month": 12.0, "week": 365.25 / 7}
STEP_DAYS = {"month": 30, "week": 7}


class Moving(ABC):
    """The chances to move at each step of a forecast. Step 1 is the first after today."""

    @property
    @abstractmethod
    def steps(self) -> int: ...

    @abstractmethod
    def at(self, number: int, here: NDArray[np.int64] | None = None) -> Numbers:
        """One table for all loans, or one for each loan. `here` picks loans by their place."""


@dataclass(frozen=True)
class SameForAll(Moving):
    """Every loan follows the same table of moves."""

    tables: Sequence[Numbers]

    @property
    def steps(self) -> int:
        return len(self.tables)

    def at(self, number: int, here: NDArray[np.int64] | None = None) -> Numbers:
        return self.tables[number - 1]


@dataclass(frozen=True)
class Moves:
    """What was learned. "chance" is 5 by 7, "payments" is 5 by 6 (no column for paid off)."""

    chance: Numbers
    payments: Numbers
    seen: NDArray[np.int64]
    counted: Numbers
    own_weight: float
    weights: Numbers
    by_step: list[Numbers]


def status_numbers(column: str = "status") -> pl.Expr:
    """The place of a status in the fixed order, from 0 for on time to 6 for paid off."""
    order = {name: place for place, name in enumerate(spec.statuses())}
    return pl.col(column).replace_strict(order, default=None, return_dtype=pl.Int64)


def is_last_payment(a_year: float) -> pl.Expr:
    """True if the loan was due to end anyway, so paying it off is not an early payoff."""
    due = pl.col("balance") * (1 + pl.col("interest_rate") / a_year)
    return (pl.col("steps_left") <= 1) | (due <= 1.01 * pl.col("scheduled_payment"))


def _table(rows: pl.DataFrame, target: str, size: int) -> NDArray[np.int64]:
    counts = np.zeros((size, 7), dtype=np.int64)
    for start, end, count in rows.group_by("from", target).agg(pl.len()).iter_rows():
        counts[start, end] = count
    return counts


def learn_moves(
    loans: pl.DataFrame, settings: Settings, built_in_payments: Numbers | None = None
) -> Moves:
    """Count the moves in the history and mix them with a starting table."""
    engine = spec.load("engine")
    a_year = STEPS_IN_YEAR[settings["time_step"]]
    rows = loans.filter(pl.col("next_status").is_not_null()).with_columns(
        status_numbers().alias("from"), status_numbers("next_status").alias("to")
    )
    seen = _table(rows, "to", 7)
    rows = rows.filter(pl.col("from") < OPEN).with_columns(
        # A loan that ends as planned was on time. It is not an early payoff.
        pl.when((pl.col("to") == PAID_OFF) & is_last_payment(a_year))
        .then(0)
        .otherwise("to")
        .alias("counted")
    )
    counts = _table(rows, "counted", OPEN).astype(np.float64)
    typed = settings["typed_moves"]
    start = np.array(typed or engine["starter_moves"], dtype=np.float64)
    start_weight = float(engine["typed_weight"] if typed else engine["starter_weight"])
    totals = counts.sum(axis=1)
    weights = totals + start_weight
    chance = (counts + start_weight * start) / weights[:, None]
    by_step = [
        _table(rows.filter(pl.col("period") == period), "counted", OPEN).astype(np.float64)
        for period in rows["period"].unique().sort()
    ]
    return Moves(
        chance=keep_order(chance, weights),
        payments=_learn_payments(rows, settings, a_year, built_in_payments),
        seen=seen,
        counted=totals,
        own_weight=float(totals.sum() / weights.sum()),
        weights=weights,
        by_step=by_step,
    )


def keep_order(chance: Numbers, weights: Numbers) -> Numbers:
    """Make sure a later loan is never safer than a less late one.

    With few loans, luck can make a late band look safer than the band before it. Neighbouring
    bands that are in the wrong order are averaged. This also makes sure that a worse economy
    can never lower losses.
    """
    order = [PAID_OFF, 0, 1, 2, 3, 4, DEFAULT]
    at_least = np.cumsum(chance[:, order][:, ::-1], axis=1)[:, ::-1]
    for column in range(1, 7):
        at_least[:, column] = _rising(at_least[:, column], weights)
    at_least[:, 0] = 1.0
    parts = at_least - np.concatenate([at_least[:, 1:], np.zeros((OPEN, 1))], axis=1)
    result = np.zeros_like(chance)
    result[:, order] = np.maximum(parts, 0.0)
    return np.asarray(result / result.sum(axis=1, keepdims=True))


def _rising(values: Numbers, weights: Numbers) -> Numbers:
    """The closest list that never falls, found by averaging neighbours."""
    blocks: list[tuple[float, float, int]] = []
    for value, weight in zip(values.tolist(), weights.tolist(), strict=True):
        blocks.append((value, weight, 1))
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            (v1, w1, n1), (v2, w2, n2) = blocks[-2], blocks[-1]
            blocks[-2:] = [((v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2)]
    return np.array([value for value, _, count in blocks for _ in range(count)])


def planned_payments(settings: Settings) -> Numbers:
    """Payments that must have arrived for each move, worked out from the days alone.

    A loan that stays 30 days late for a month has made one payment. A loan that goes from 60 days
    late to on time has made three.
    """
    step = STEP_DAYS[settings["time_step"]]
    starts = [0, *settings["late_bands"]]
    ends = [*settings["late_bands"], None]
    payments = np.zeros((OPEN, OPEN + 1))
    for i in range(OPEN):
        for j in range(OPEN):
            if i == j:
                end = ends[i]
                width = 1.0 if i == 0 else (0.0 if end is None else step / (end - starts[i]))
                payments[i, j] = min(1.0, width)
            else:
                payments[i, j] = max(0.0, 1 - (starts[j] - starts[i]) / step)
    return payments


def _learn_payments(
    rows: pl.DataFrame, settings: Settings, a_year: float, built_in: Numbers | None
) -> Numbers:
    """Compare what was paid with what was due, for each kind of move."""
    planned = planned_payments(settings) if built_in is None else built_in
    due = pl.col("scheduled_payment")
    if rows["amount_paid"].is_not_null().any():
        # The payment for a move sits on the row after it.
        paid, against = pl.col("next_paid"), due
    else:
        interest = pl.col("balance") * pl.col("interest_rate") / a_year
        paid, against = pl.col("balance") - pl.col("next_balance"), due - interest
    usable = rows.filter(
        (pl.col("to") < PAID_OFF)
        & ~is_last_payment(a_year)
        & paid.is_not_null()
        & (against > 0)
        & ((pl.col("to") != DEFAULT) | (rows["amount_paid"].is_not_null().any()))
    )
    sums = usable.group_by("from", "to").agg(
        paid.sum().alias("paid"), against.sum().alias("due"), pl.len().alias("count")
    )
    weight = float(spec.load("engine")["payment_weight"])
    result = planned.copy()
    for start, end, got, wanted, count in sums.iter_rows():
        found = min(max(got / wanted, 0.0), 12.0)
        result[start, end] = (found * count + planned[start, end] * weight) / (count + weight)
    return result


def add_next_values(loans: pl.DataFrame) -> pl.DataFrame:
    """Put the payment and balance of the next step next to each row."""
    follows = pl.col("period").shift(-1).over("loan_id") == pl.col("period") + 1
    return loans.sort("loan_id", "period").with_columns(
        pl.when(follows).then(pl.col("amount_paid").shift(-1).over("loan_id")).alias("next_paid"),
        pl.when(follows).then(pl.col("balance").shift(-1).over("loan_id")).alias("next_balance"),
    )
