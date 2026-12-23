"""Turn the monthly move model into forecasts of cash, defaults and losses for one pool.

1. Compare the model with what the pool did in its last known months, and correct it.
2. Move every loan forward, month by month, with its balance.
3. Add up the cash, the defaults and the losses. Money that comes back follows a curve.
"""

from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.typing import NDArray

from pipeline.move_data import AHEAD, LOAN_FACTS, TIME_FACTS, with_time_facts
from pipeline.move_model import STATUSES, Floats, SplitModel, chances, raw_scores, table

OPEN = 5
DEFAULT, PAID_OFF = 5, 6
LOOK_BACK = 6  # months that are compared with the model
PRIOR = 40.0  # loans. Rows with fewer moves than this stay close to the model
CALM = 15_000  # on-time loans in the comparison, over all months together


def thin(rows: pl.DataFrame, calm: int, seed: int) -> pl.DataFrame:
    """Keep every late loan and at most this many that are on time, with their weight."""
    late = rows.filter(pl.col("status") > 0).with_columns(weight=pl.lit(1.0))
    quiet = rows.filter(pl.col("status") == 0)
    share = max(quiet.height / calm, 1.0) if calm else 1.0
    if share > 1:
        quiet = quiet.sample(calm, seed=seed)
    return pl.concat([late, quiet.with_columns(weight=pl.lit(share))])


def one_step_scores(model: SplitModel, rows: pl.DataFrame) -> Floats:
    """The scores for the next month, for loans in the status they have now."""
    ready = with_time_facts(
        rows.with_columns(
            months_ahead=pl.lit(0.0, pl.Float32), status=pl.col("status").cast(pl.Float32)
        )
    )
    values = table(ready)
    return raw_scores(model.loan, values) + raw_scores(model.time, values)


def correction(
    scores: Floats, before: NDArray[np.int64], after: NDArray[np.int64], weight: Floats
) -> Floats:
    """What to add to the scores of each status so that the model fits the recent past.

    A few steps of matching expected to real counts. Rare moves are pulled towards the model.
    """
    real = np.zeros((OPEN, STATUSES))
    np.add.at(real, (before, after), weight)
    count = real.sum(axis=1, keepdims=True)

    def expected(add: Floats) -> Floats:
        sums = np.zeros((OPEN, STATUSES))
        np.add.at(sums, before, chances(scores + add[before]) * weight[:, None])
        return sums + 1e-9

    add = np.zeros((OPEN, STATUSES))
    start = expected(add)
    # What we aim for lies between the real counts and the model. More loans mean more weight on
    # the real counts.
    pull = PRIOR * start / start.sum(axis=1, keepdims=True)
    aim = (real + pull) * np.maximum(count, 1e-9) / (count + PRIOR) + 1e-12
    for _ in range(6):
        add += np.log(aim / expected(add))
        add -= (add * aim).sum(axis=1, keepdims=True) / aim.sum(axis=1, keepdims=True)
    add[count[:, 0] == 0] = 0
    return np.clip(add, -6, 6)


def loan_and_time_scores(
    model: SplitModel, loans: pl.DataFrame, steps: int
) -> tuple[Floats, Floats, NDArray[np.int64]]:
    """The loan part (loan, status, next), the time part (kind, step, status, next) and the kind.

    Loans with the same age and months left are of one kind and share the time part.
    """
    blank = [pl.lit(None, pl.Float32).alias(name) for name in (*TIME_FACTS, "status_for_time")]
    loan = raw_scores(model.loan, table_for(loans.with_columns(*blank), OPEN))
    kinds = loans.select("age", "months_left").unique(maintain_order=True).with_row_index("kind")
    kind = loans.join(kinds, on=["age", "months_left"], maintain_order="left")["kind"].to_numpy()
    facts = [pl.lit(None, pl.Float32).alias(name) for name in LOAN_FACTS]
    many = kinds.select("age", "months_left", *facts, month=pl.lit(loans["month"][0]))
    parts = []
    for step in range(steps):
        rows = with_time_facts(many.with_columns(months_ahead=pl.lit(float(step), pl.Float32)))
        ahead = pl.lit(float(min(step, AHEAD - 1)), pl.Float32)
        parts.append(table_for(rows.with_columns(months_ahead=ahead), OPEN))
    time = raw_scores(model.time, np.concatenate(parts)).reshape(steps, OPEN, -1, STATUSES)
    return (
        loan.reshape(OPEN, loans.height, STATUSES).transpose(1, 0, 2),
        time.transpose(2, 0, 1, 3),
        kind.astype(np.int64),
    )


def table_for(rows: pl.DataFrame, statuses: int) -> NDArray[np.float32]:
    """The same rows once for each status."""
    parts = [
        table(rows.with_columns(status=pl.lit(float(place), pl.Float32)))
        for place in range(statuses)
    ]
    return np.concatenate(parts)


@dataclass
class MoneyRates:
    """How money follows the moves, from the pool's own recent months."""

    paid_share: Floats  # part of the scheduled payment that arrives, by status before and after
    payoff_extra: float  # cash of a payoff for each 1 of balance
    lost_share: float  # part of the balance that is charged off at default
    came_back: Floats  # part of a charge-off that comes back in each month after it


@dataclass
class Projection:
    cash: Floats
    defaults: Floats
    charged_off: Floats


def project(
    loan_part: Floats,
    time_part: Floats,
    kind: NDArray[np.int64],
    add: Floats,
    status: NDArray[np.int64],
    balance: Floats,
    payment: Floats,
    rate: Floats,
    weight: Floats,
    money: MoneyRates,
) -> Projection:
    """Move all loans forward. A loan with weight 5 stands for five loans."""
    count, steps = len(balance), time_part.shape[1]
    in_status = np.zeros((count, OPEN))
    in_status[np.arange(count), status] = weight
    owed = in_status * balance[:, None]
    cash, defaults, lost = np.zeros(steps), np.zeros(steps), np.zeros(steps)
    monthly = (rate / 12)[:, None, None]
    for step in range(steps):
        move = chances(loan_part + time_part[kind, step] + add[None])
        flow = in_status[:, :, None] * move
        money_flow = owed[:, :, None] * move
        due = flow[:, :, :OPEN] * payment[:, None, None] * money.paid_share[None]
        interest = money_flow[:, :, :OPEN] * monthly
        # A payment cannot be more than what is owed.
        paid = np.minimum(due, money_flow[:, :, :OPEN] + interest)
        principal = np.maximum(paid - interest, 0)
        payoff = money_flow[:, :, PAID_OFF].sum() * money.payoff_extra
        cash[step] = paid.sum() + payoff
        defaults[step] = flow[:, :, DEFAULT].sum()
        lost[step] = money_flow[:, :, DEFAULT].sum() * money.lost_share
        in_status = flow[:, :, :OPEN].sum(axis=1)
        owed = (money_flow[:, :, :OPEN] - principal).sum(axis=1)
    return Projection(cash, defaults, lost)


def comes_back(charged_off: Floats, months: int, curve: Floats) -> Floats:
    """The money that comes back in each forecast month, from old and new charge-offs.

    `charged_off` holds the known months, then the skipped ones, then the forecast months.
    """
    amounts = np.nan_to_num(charged_off)
    whole = np.convolve(amounts, curve)[: len(amounts)]
    return np.asarray(whole[-months:], dtype=np.float64)


__all__ = ["CALM", "LOOK_BACK", "MoneyRates", "Projection", "correction", "project"]
