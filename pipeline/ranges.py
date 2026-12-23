"""Correct forecasts with past errors, and give each one an honest range.

It works in two steps, and both use only results that were known at the time:

1. Look at what the results were for each 1 forecast. The middle one corrects the forecast, and the
   values that held 80% of the results give the range.
2. Look back at the ranges that step 1 gave in earlier years. If they held less than 80% of the
   results, make the new ranges wider by the factor that would have been right.
"""

import polars as pl

RANGE = 0.8  # the real value should be inside the range 80% of the time
ALL_SIZES = -1  # used when a size has no results yet
SIZES = (30.0, 300.0)  # expected defaults that split small, middle and large
ENOUGH = 100  # results before past ranges can be judged
WIDEST = 5.0
KEYS = ("method", "target", "horizon")


def size_group(defaults: pl.Expr) -> pl.Expr:
    return pl.when(defaults < SIZES[0]).then(0).when(defaults < SIZES[1]).then(1).otherwise(2)


def past_ratios(rows: pl.DataFrame) -> pl.DataFrame:
    """What results were for each 1 forecast: the middle one, and the range that holds 80%."""
    defaults = rows.filter(pl.col("target") == "defaults").select(
        "cik", "made", "method", "horizon", group=size_group(pl.col("forecast"))
    )
    joined = rows.join(defaults, on=["cik", "made", "method", "horizon"])
    ratio = pl.col("actual") / pl.col("forecast")
    every = joined.with_columns(group=pl.lit(ALL_SIZES, pl.Int32))
    return (
        pl.concat([joined, every])
        .filter(pl.col("forecast") > 0)
        .group_by(*KEYS, "group")
        .agg(
            ratio.quantile((1 - RANGE) / 2).alias("low"),
            ratio.median().alias("middle"),
            ratio.quantile((1 + RANGE) / 2).alias("high"),
            pl.len().alias("windows"),
        )
    )


def known_before(rows: pl.DataFrame, month: int) -> pl.DataFrame:
    """Forecasts whose results were public before this month.

    A result is known two months after the last month of its window.
    """
    return rows.filter(pl.col("made") + pl.col("horizon") + 1 < month)


def corrected(rows: pl.DataFrame, ratios: pl.DataFrame) -> pl.DataFrame:
    """Step 1: each forecast times the middle ratio, with a low and a high end."""
    ends = ["low", "middle", "high"]
    raw = pl.col("forecast")
    defaults = rows.filter(pl.col("target") == "defaults").select(
        "cik", "made", "method", "horizon", group=size_group(raw)
    )
    ratios = ratios.drop("windows")
    every = ratios.filter(pl.col("group") == ALL_SIZES).drop("group")
    return (
        rows.join(defaults, on=["cik", "made", "method", "horizon"], how="left")
        .join(ratios, on=[*KEYS, "group"], how="left")
        .join(every, on=KEYS, how="left", suffix="_all")
        .with_columns(pl.coalesce(name, f"{name}_all").alias(name) for name in ends)
        .with_columns(
            raw=raw,
            forecast=raw * pl.col("middle").fill_null(1.0),
            low=raw * pl.col("low"),
            high=raw * pl.col("high"),
        )
        .drop("group", "middle", *(f"{name}_all" for name in ends))
    )


def range_factors(judged: pl.DataFrame) -> pl.DataFrame:
    """Step 2: how much wider the past ranges had to be to hold 80% of the results. Never less
    than 1."""
    middle, actual = pl.col("forecast"), pl.col("actual")
    above = (actual - middle) / (pl.col("high") - middle)
    below = (middle - actual) / (middle - pl.col("low"))
    needed = pl.when(actual >= middle).then(above).otherwise(below)
    return (
        judged.filter(pl.col("low").is_not_null())
        .with_columns(needed=needed)
        .filter(pl.col("needed").is_finite())
        .group_by(KEYS)
        .agg(pl.col("needed").quantile(RANGE).clip(1.0, WIDEST).alias("factor"), pl.len())
        .filter(pl.col("len") >= ENOUGH)
        .drop("len")
    )


def widened(rows: pl.DataFrame, factors: pl.DataFrame) -> pl.DataFrame:
    """Move both ends away from the forecast. Cash and defaults cannot be negative."""
    middle, factor = pl.col("forecast"), pl.col("factor").fill_null(1.0)
    low = middle - factor * (middle - pl.col("low"))
    return (
        rows.join(factors, on=KEYS, how="left")
        .with_columns(
            low=pl.when(pl.col("target") == "net_losses").then(low).otherwise(low.clip(0)),
            high=middle + factor * (pl.col("high") - middle),
        )
        .drop("factor")
    )


def with_past_errors(rows: pl.DataFrame) -> pl.DataFrame:
    """Do both steps for each year of the test, as they would have been done then."""
    rows = rows.with_columns(year=pl.col("made") // 12)
    years = rows["year"].unique().sort().to_list()
    first_step = pl.concat(
        corrected(rows.filter(pl.col("year") == year), past_ratios(known_before(rows, year * 12)))
        for year in years
    )
    return pl.concat(
        widened(
            first_step.filter(pl.col("year") == year),
            range_factors(known_before(first_step, year * 12)),
        )
        for year in years
    )


def for_today(rows: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The ratios and the range factors from all results so far."""
    years = (rows["made"] // 12).unique().to_list()
    judged = pl.concat(
        corrected(
            rows.filter(pl.col("made") // 12 == year), past_ratios(known_before(rows, year * 12))
        )
        for year in years
    )
    return past_ratios(rows), range_factors(judged)
