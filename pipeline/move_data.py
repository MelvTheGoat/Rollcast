"""Build rows to learn from: how each loan moved in a month, seen from an earlier forecast date.

A row says: standing at the forecast date we knew this about the loan. Then, some months later, it
had this status, and in the next month it moved to that one. So the model learns to look ahead with
facts that do not change after the forecast date, as it must do in real use.

The facts are ones that a normal loan file has. The lender's name, the state and the car are left
out on purpose. So is the amount, because it means something else in another currency.
"""

from dataclasses import dataclass

import numpy as np
import polars as pl

from pipeline.car_pool import GONE, GONE_DEFAULT_DAYS, status

# What is known about the loan on the forecast date. Each must be possible to work out from a
# lender's own file.
LOAN_FACTS = (
    "score",
    "rate",
    "term",
    "loan_to_value",
    "payment_share",
    "balance_share",
    "worst_3",
    "worst_12",
    "late_months_12",
    "paid_share_3",
    "extended_12",
    "status_at_date",
    "months_known",
)
# What changes with time and is known in advance.
TIME_FACTS = ("age", "months_left", "months_ahead", "season")
AHEAD = 12  # the longest look ahead that is learned
# Parts of the moves that are kept. Every default is kept.
QUIET_SHARE = 0.01  # loans that stay on time
PAID_SHARE = 0.1  # loans on time that are paid off
LATE_SHARE = 0.2  # all other moves of late loans, and loans that become late
# Some rows are changed to look like a file with less in it, so the model can also work with that.
HIDE = 0.15  # the chance that one group of facts is hidden
NOT_KNOWN = -1  # in the last 12 months, for months without a file
ONE_FILE = 0.2  # the chance that only one month of the loan is known
HIDDEN_TOGETHER = (
    ("score",),
    ("loan_to_value",),
    ("payment_share", "balance_share"),
    ("term", "age"),
    ("paid_share_3",),
    ("extended_12",),
)


@dataclass(frozen=True)
class Sample:
    quiet: float = QUIET_SHARE
    paid: float = PAID_SHARE
    late: float = LATE_SHARE


def month_table(facts: pl.DataFrame, months: pl.DataFrame, past: bool = False) -> pl.DataFrame:
    """One row for each loan and month while it is open, with all facts and the next status.

    With "past", each row also holds the last 12 months one by one. Only the neural network that
    the model is compared with uses them.
    """
    last = months["month"].max()
    fixed = facts.select(
        "loan",
        "start",
        # A few files give percents here. No car loan costs 60% a year.
        pl.when(pl.col("start_rate") > 0.6)
        .then(pl.col("start_rate") / 100)
        .otherwise("start_rate")
        .alias("start_rate"),
        pl.col("score").cast(pl.Float32),
        (pl.col("amount") / 100).cast(pl.Float32).alias("amount"),
        pl.col("term").cast(pl.Float32),
        pl.when(pl.col("vehicle_value") > 0)
        .then((pl.col("amount") / pl.col("vehicle_value")).clip(0, 5))
        .cast(pl.Float32)
        .alias("loan_to_value"),
    )
    rows = months.sort("loan", "month").with_columns(status=status())
    gone = (pl.col("left") == GONE) & (pl.col("month") < last)
    after_gone = pl.when(pl.col("days_late") >= GONE_DEFAULT_DAYS).then(5).otherwise(6)
    follows = pl.col("month").shift(-1).over("loan") == pl.col("month").dt.offset_by("1mo")
    rows = rows.with_columns(
        next_status=pl.when(gone)
        .then(after_gone)
        .when(follows)
        .then(pl.col("status").shift(-1).over("loan"))
        .cast(pl.Int8),
        # What happened to the money in the next month. A loan that vanished was paid or lost.
        next_paid=pl.when(gone & (after_gone == 6))
        .then("balance")
        .when(follows)
        .then(pl.col("paid").shift(-1).over("loan")),
        next_charged_off=pl.when(gone & (after_gone == 5))
        .then("balance")
        .when(follows)
        .then(pl.col("charged_off").shift(-1).over("loan")),
    )
    rows = rows.filter(pl.col("status").is_between(0, 4)).join(fixed, on="loan")
    # Some lenders fill in the scheduled payment in odd ways when a loan is late. The payment that
    # pays off the loan over its term is steady, and it uses nothing from later months.
    monthly = pl.col("start_rate") / 12
    level = pl.col("amount") * monthly / (1 - (1 + monthly) ** -pl.col("term"))
    payment = pl.when(monthly > 0).then(level).otherwise(pl.col("amount") / pl.col("term"))

    def last_months(value: pl.Expr, count: int, how: str) -> pl.Expr:
        rolled = {
            "max": value.rolling_max(count, min_samples=1),
            "sum": value.rolling_sum(count, min_samples=1),
        }[how]
        return rolled.over("loan")

    late = (pl.col("status") > 0).cast(pl.Float32)
    paid = last_months(pl.col("paid").cast(pl.Float64), 3, "sum")
    due = last_months(payment.cast(pl.Float64) * 100, 3, "sum")
    start = pl.coalesce(pl.col("start"), pl.col("month").min().over("loan"))
    age = (pl.col("month").dt.year() - start.dt.year()) * 12
    age = age + pl.col("month").dt.month() - start.dt.month()
    share = (pl.col("paid") / (payment * 100) * 10).fill_nan(None).clip(0, 30).round()
    whole_past = {
        "past_status": pl.col("status").cast(pl.Int8),
        "past_paid": share.cast(pl.Int8),
    }
    return rows.select(
        *(
            pl.concat_arr(
                values.shift(back).over("loan").fill_null(NOT_KNOWN) for back in range(AHEAD)
            ).alias(name)
            for name, values in whole_past.items()
            if past
        ),
        "loan",
        "month",
        "status",
        "next_status",
        (pl.col("balance") / 100).alias("balance"),
        (pl.col("next_paid") / 100).alias("next_paid"),
        (pl.col("next_charged_off") / 100).alias("next_charged_off"),
        payment.cast(pl.Float32).alias("payment"),
        "score",
        (pl.col("rate") / 1e5).cast(pl.Float32).alias("rate"),
        "amount",
        "term",
        "loan_to_value",
        (payment / pl.col("amount")).cast(pl.Float32).alias("payment_share"),
        (pl.col("balance") / 100 / pl.col("amount")).cast(pl.Float32).alias("balance_share"),
        last_months(pl.col("status").cast(pl.Float32), 3, "max").alias("worst_3"),
        last_months(pl.col("status").cast(pl.Float32), 12, "max").alias("worst_12"),
        last_months(late, 12, "sum").alias("late_months_12"),
        pl.when(due > 0).then((paid / due).clip(0, 3)).cast(pl.Float32).alias("paid_share_3"),
        last_months(pl.col("extended").cast(pl.Float32), 12, "sum").alias("extended_12"),
        pl.col("status").cast(pl.Float32).alias("status_at_date"),
        age.clip(0).cast(pl.Float32).alias("age"),
        pl.when(pl.col("months_left") > 0)
        .then("months_left")
        .otherwise((pl.col("term") - age).clip(0))
        .cast(pl.Float32)
        .alias("months_left"),
        pl.int_range(pl.len()).over("loan").cast(pl.Int16).alias("months_seen"),
        (pl.int_range(pl.len()).over("loan") + 1)
        .clip(1, 12)
        .cast(pl.Float32)
        .alias("months_known"),
    )


def training_rows(table: pl.DataFrame, seed: int, sample: Sample | None = None) -> pl.DataFrame:
    """A weighted sample of moves. Every default is kept."""
    sample = sample or Sample()
    moves = table.filter(pl.col("next_status").is_not_null())
    calm = pl.col("status") == 0
    keep = (
        pl.when(calm & (pl.col("next_status") == 0))
        .then(sample.quiet)
        .when(calm & (pl.col("next_status") == 6))
        .then(sample.paid)
        .when(pl.col("next_status") == 5)
        .then(1.0)
        .otherwise(sample.late)
    )
    random = np.random.default_rng(seed)
    moves = moves.with_columns(share=keep, luck=pl.Series(random.random(moves.height)))
    moves = moves.filter(pl.col("luck") < pl.col("share"))
    # Pick a forecast date for each row, from the same month up to 11 months earlier.
    longest = np.minimum(moves["months_seen"].to_numpy(), AHEAD - 1)
    ahead = random.integers(0, longest + 1)
    targets = moves.select(
        "loan",
        pl.col("month").alias("moved_from"),
        "status",
        "next_status",
        pl.Series("months_ahead", ahead, pl.Float32),
        (1 / pl.col("share")).cast(pl.Float32).alias("weight"),
    ).with_columns(
        month=pl.col("moved_from").dt.offset_by(
            pl.format("-{}mo", pl.col("months_ahead").cast(pl.Int32))
        )
    )
    known = table.drop("status", "next_status", "months_seen")
    rows = targets.join(known, on=["loan", "month"], how="inner")
    return hide_some(with_time_facts(rows), random).select(
        "month",
        "moved_from",
        pl.col("status").cast(pl.Float32),
        "next_status",
        "weight",
        *LOAN_FACTS,
        *TIME_FACTS,
        *(name for name in ("past_status", "past_paid") if name in table.columns),
    )


def hide_some(rows: pl.DataFrame, random: np.random.Generator) -> pl.DataFrame:
    """Make some rows look like they come from a file with fewer columns or only one month."""
    luck = random.random((rows.height, len(HIDDEN_TOGETHER) + 1))
    for place, names in enumerate(HIDDEN_TOGETHER):
        hidden = pl.Series(luck[:, place] < HIDE)
        rows = rows.with_columns(
            pl.when(hidden).then(None).otherwise(pl.col(name)).alias(name) for name in names
        )
    now = pl.col("status_at_date")
    one_file = {
        "worst_3": now,
        "worst_12": now,
        "late_months_12": (now > 0).cast(pl.Float32),
        "paid_share_3": pl.lit(None, pl.Float32),
        "extended_12": pl.lit(None, pl.Float32),
        "months_known": pl.lit(1, pl.Float32),
    }
    unknown = pl.lit(NOT_KNOWN, pl.Int8)
    if "past_status" in rows.columns:
        one_file |= {
            "past_status": pl.concat_arr(now.cast(pl.Int8), *([unknown] * (AHEAD - 1))),
            "past_paid": pl.concat_arr([unknown] * AHEAD),
        }
    single = pl.Series(luck[:, -1] < ONE_FILE)
    return rows.with_columns(
        pl.when(single).then(value).otherwise(pl.col(name)).alias(name)
        for name, value in one_file.items()
    )


def with_time_facts(rows: pl.DataFrame) -> pl.DataFrame:
    """Move age and months left from the forecast date to the month of the move."""
    target = pl.col("month").dt.month().cast(pl.Float32) + pl.col("months_ahead")
    return rows.with_columns(
        (pl.col("age") + pl.col("months_ahead")).alias("age"),
        (pl.col("months_left") - pl.col("months_ahead")).clip(0).alias("months_left"),
        # The month the loan moves into: 1 is January.
        ((target % 12) + 1).alias("season"),
    )
