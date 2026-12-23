"""Forecast one pool with the monthly move model, from what was known in one month."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

import numpy as np
import polars as pl

from pipeline.baselines import Forecast
from pipeline.car_pool import DEFAULT as LEFT_DEFAULT
from pipeline.move_model import Floats, SplitModel
from pipeline.pool_history import DEFAULT, OPEN, PAID_OFF, History, month_date, month_number
from pipeline.project import (
    CALM,
    LOOK_BACK,
    MoneyRates,
    comes_back,
    correction,
    loan_and_time_scores,
    one_step_scores,
    project,
    thin,
)

AGES = 37  # months after a charge-off in which money can come back
EVERYONE = ""
FEW = 20_000.0  # dollars. With less than this to compare, the curve hardly changes
SCALES = (0.4, 2.0)  # the curve never changes by more than this


def recoveries(months: pl.DataFrame, totals: pl.DataFrame) -> pl.DataFrame:
    """Money that came back, by the month of the charge-off and the months after it."""
    out = months.filter(pl.col("left") == LEFT_DEFAULT).select("loan", default="month")
    known = totals.filter("has_recovered")["month"].to_list()
    lost = (
        months.join(out, on="loan")
        .group_by("default")
        .agg((pl.col("charged_off").sum() / 100).alias("charged_off"))
    )
    back = (
        months.join(out, on="loan")
        .filter(pl.col("month") >= pl.col("default"))
        .group_by("default", "month")
        .agg((pl.col("recovered").sum() / 100).alias("recovered"))
    )
    grid = lost.join(pl.DataFrame({"month": known}, schema={"month": pl.Date()}), how="cross")
    grid = grid.filter(pl.col("month") >= pl.col("default"))
    return (
        grid.join(back, on=["default", "month"], how="left")
        .with_columns(pl.col("recovered").fill_null(0.0))
        .sort("default", "month")
    )


@dataclass
class RecoveryCurves:
    """For each lender: the part of a charge-off that comes back 0, 1, 2 ... months later."""

    curves: Mapping[str, Floats] = field(default_factory=dict)

    @classmethod
    def known_in(cls, tables: pl.DataFrame, newest: int) -> "RecoveryCurves":
        """`tables` holds the recoveries of all pools, with their lender."""
        month = pl.col("month").dt.year() * 12 + pl.col("month").dt.month() - 1
        default = pl.col("default").dt.year() * 12 + pl.col("default").dt.month() - 1
        rows = tables.with_columns(number=month, age=month - default)
        rows = rows.filter((pl.col("number") <= newest) & (pl.col("age") < AGES))
        curves = {}
        groups: Iterable[tuple[str, pl.DataFrame]] = [
            (EVERYONE, rows),
            *(
                (str(key[0]), part)
                for key, part in rows.partition_by("lender", as_dict=True).items()
            ),
        ]
        for name, part in groups:
            sums = part.group_by("age").agg(pl.col("recovered", "charged_off").sum())
            curve = np.zeros(AGES)
            back, lost = sums["recovered"].to_numpy(), sums["charged_off"].to_numpy()
            curve[sums["age"].to_numpy()] = np.where(lost > 0, back / np.maximum(lost, 1), 0)
            curves[name] = curve
        return cls(curves)

    def of(self, lender: str) -> Floats:
        curve = self.curves.get(lender)
        if curve is None or curve.sum() <= 0.02:
            curve = self.curves.get(EVERYONE, np.zeros(AGES))
        return curve


def fit_to_recent(curve: Floats, known: History) -> Floats:
    """Raise or lower the curve so that it fits what came back in the pool's last months.

    The price of used cars moves what comes back for all loans at the same time.
    """
    expected = np.convolve(np.nan_to_num(known.charged_off), curve)[: known.months]
    real, expected = known.recovered[-LOOK_BACK:], expected[-LOOK_BACK:]
    there = np.isfinite(real)
    scale = (real[there].sum() + FEW) / (expected[there].sum() + FEW)
    return np.asarray(curve * np.clip(scale, *SCALES), dtype=np.float64)


def money_rates(recent: pl.DataFrame, curve: Floats) -> MoneyRates:
    """How much of each payment arrived in the last months, for each move."""
    before, after = recent["status"].to_numpy(), recent["next_status"].to_numpy()
    paid = recent["next_paid"].fill_null(0).to_numpy()
    due = recent["payment"].fill_null(0).to_numpy().astype(np.float64)
    stays = after < OPEN
    got, asked = np.zeros((OPEN, OPEN)), np.zeros((OPEN, OPEN))
    np.add.at(got, (before[stays], after[stays]), paid[stays])
    np.add.at(asked, (before[stays], after[stays]), due[stays])
    # A move that is rare in this pool uses a guess: one payment, and one more for each month
    # that the borrower catches up.
    caught_up = np.subtract.outer(np.arange(OPEN), np.arange(OPEN))
    usual = np.clip(1.0 + caught_up, 0, 3)
    weight = 20 * float(np.median(due)) if len(due) else 1.0
    share = (got + weight * usual) / np.maximum(asked + weight, 1e-9)
    balance = recent["balance"].to_numpy()
    off, bad = after == PAID_OFF, after == DEFAULT
    extra = float(paid[off].sum() / max(balance[off].sum(), 1.0)) if off.any() else 1.0
    lost = recent["next_charged_off"].fill_null(0).to_numpy()
    lost_share = float((lost[bad].sum() + 20_000) / (balance[bad].sum() + 20_000))
    return MoneyRates(share, float(np.clip(extra, 0.5, 1.2)), min(lost_share, 1.2), curve)


def forecast_pool(
    model: SplitModel,
    pool: pl.DataFrame,
    newest: int,
    skip: int,
    months: int,
    charged_off: Floats,
    curve: Floats,
    calm_loans: int = 0,
) -> Forecast | None:
    """`pool` is the month table. `charged_off` holds the known months up to the newest.

    With `calm_loans`, only a weighted sample of the loans that are on time is moved forward. The
    tests on past months use this to save time.
    """
    number = pl.col("month").dt.year() * 12 + pl.col("month").dt.month() - 1
    pool = pool.with_columns(number=number)
    now = pool.filter(pl.col("number") == newest)
    # Moves that end after the newest month are not known yet.
    recent = pool.filter(
        pl.col("number").is_between(newest - LOOK_BACK, newest - 1)
        & pl.col("next_status").is_not_null()
    )
    if now.is_empty() or recent["number"].n_unique() < 2:
        return None
    checked = thin(recent, CALM, newest)
    now = thin(now, calm_loans, newest)
    add = correction(
        one_step_scores(model, checked),
        checked["status"].to_numpy().astype(np.int64),
        checked["next_status"].to_numpy().astype(np.int64),
        checked["weight"].to_numpy(),
    )
    loan_part, time_part, kind = loan_and_time_scores(model, now, skip + months)
    done = project(
        loan_part,
        time_part,
        kind,
        add,
        now["status"].to_numpy().astype(np.int64),
        now["balance"].to_numpy().astype(np.float64),
        now["payment"].fill_null(0).to_numpy().astype(np.float64),
        now["rate"].fill_null(0).to_numpy().astype(np.float64),
        now["weight"].to_numpy(),
        money_rates(recent, curve),
    )
    back = comes_back(np.concatenate([charged_off, done.charged_off]), months, curve)
    return {
        "cash": done.cash[skip:],
        "defaults": done.defaults[skip:],
        "net_losses": done.charged_off[skip:] - back,
    }


__all__ = ["RecoveryCurves", "forecast_pool", "month_date", "month_number", "recoveries"]
