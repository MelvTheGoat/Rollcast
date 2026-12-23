"""Correct forecasts with past errors, and give each one an honest range.

It works in two steps, and both use only results that were known at the time:

1. Look at what the results were for each 1 forecast. The middle one corrects the forecast, and the
   values that held 80% of the results give the range.
2. Look back at the ranges of the last three years. If they held less than 80% of the results, make
   the new ranges wider by the factor that would have been right.

The model gets the range but not the correction. It already corrects itself with the last months of
each pool. The results page also shows the errors the other way around.
"""

from dataclasses import dataclass
from typing import Any

import polars as pl

RANGE = 0.8  # the real value should be inside the range 80% of the time
ALL_SIZES = -1  # used when a size has no results yet
SIZES = (30.0, 300.0)  # expected defaults that split small, middle and large
JUDGED = 36  # months of past ranges that are judged. Older ones say little about today
ENOUGH = 100  # results before past ranges can be judged
WIDEST = 5.0
KEYS = ("method", "target", "horizon")
CORRECTS_ITSELF = "model"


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
            with_correction=raw * pl.col("middle").fill_null(1.0),
            low=raw * pl.col("low"),
            high=raw * pl.col("high"),
        )
        .with_columns(
            forecast=pl.when(pl.col("method") == CORRECTS_ITSELF)
            .then("raw")
            .otherwise("with_correction")
        )
        # The forecast is always inside its range.
        .with_columns(
            low=pl.when(pl.col("low").is_not_null()).then(pl.min_horizontal("low", "forecast")),
            high=pl.when(pl.col("high").is_not_null()).then(pl.max_horizontal("high", "forecast")),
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


def _to_judge(rows: pl.DataFrame, month: int) -> pl.DataFrame:
    return known_before(rows, month).filter(pl.col("made") >= month - JUDGED)


def _first_step(rows: pl.DataFrame) -> pl.DataFrame:
    """Step 1 for each year, as it would have been done when that year began."""
    rows = rows.with_columns(year=pl.col("made") // 12)
    return pl.concat(
        corrected(rows.filter(pl.col("year") == year), past_ratios(known_before(rows, year * 12)))
        for year in rows["year"].unique().sort().to_list()
    )


def with_past_errors(rows: pl.DataFrame) -> pl.DataFrame:
    """Do both steps for each year of the test, as they would have been done then."""
    first = _first_step(rows)
    return pl.concat(
        widened(first.filter(pl.col("year") == year), range_factors(_to_judge(first, year * 12)))
        for year in first["year"].unique().sort().to_list()
    )


@dataclass(frozen=True)
class PastErrors:
    """What all results so far say about forecasts that are made today."""

    ratios: dict[tuple[Any, ...], dict[str, Any]]
    factors: dict[tuple[Any, ...], float]

    @classmethod
    def learn(cls, rows: pl.DataFrame) -> "PastErrors":
        # Every result here is known, so the ranges are judged up to the newest one.
        recent = pl.col("made") > pl.col("made").max() - JUDGED
        factors = range_factors(_first_step(rows).filter(recent)).select(*KEYS, "factor")
        return cls(
            {tuple(r[k] for k in (*KEYS, "group")): r for r in past_ratios(rows).to_dicts()},
            {tuple(row[:3]): row[3] for row in factors.iter_rows()},
        )

    def apply(
        self, method: str, target: str, horizon: int, raw: float, defaults: float
    ) -> tuple[float, tuple[float, float] | None]:
        """The forecast and its range. `defaults` is the number that the method expects."""
        group = sum(defaults >= size for size in SIZES)
        key = (method, target, horizon)
        past = self.ratios.get((*key, group)) or self.ratios.get((*key, ALL_SIZES))
        if past is None:
            return raw, None
        value = raw if method == CORRECTS_ITSELF else raw * past["middle"]
        factor = self.factors.get(key, 1.0)
        low = value - factor * (value - min(raw * past["low"], value))
        high = value + factor * (max(raw * past["high"], value) - value)
        return value, (low if target == "net_losses" else max(low, 0.0), high)
