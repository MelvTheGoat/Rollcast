"""Test forecasts on past months, using only what was known at the time.

A forecast made in a month uses files up to two months earlier, because lenders file about two
weeks after a month ends. It covers the month it is made in and the months after it.
"""

import argparse
import json
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

import numpy as np
import polars as pl

from pipeline.baselines import Forecast, Snapshot
from pipeline.pool_history import TARGETS, History, month_date, month_number, read_histories

HORIZONS = (1, 3, 6, 12)
SKIP = 1  # months between the newest file and the first month of the forecast
LONGEST = max(HORIZONS)
# Below this share of its first balance a pool is often bought back whole, which is not cash
# from borrowers.
SMALL_POOL = 0.1

Forecaster = Callable[[Snapshot, History], dict[str, Forecast]]


def simple(snapshot: Snapshot, pool: History) -> dict[str, Forecast]:
    return snapshot.forecasts(pool, SKIP, LONGEST)


def left_over(pool: History) -> float:
    """The share of the largest balance that is still there."""
    totals = np.nansum(pool.balance, axis=1)
    return float(totals[-1] / max(totals.max(), 1.0))


def actual_sum(pool: History, target: str, start: int, horizon: int) -> float:
    """The real total of a window, or NaN if a month of it is missing."""
    values = pool.actual[target][start - pool.first : start - pool.first + horizon]
    return float(values.sum()) if len(values) == horizon else float("nan")


def run(
    histories: Sequence[History], made: Iterable[int], forecaster: Forecaster = simple
) -> pl.DataFrame:
    """One row for each pool, month, method, target and horizon that can be scored."""
    whole = {history.cik: history for history in histories}
    rows = []
    for month in made:
        newest = month - SKIP - 1
        snapshot = Snapshot(histories, newest)
        for pool in snapshot.pools:
            # Only pools with a file for the newest month, and not close to their end.
            if pool.last != newest or not np.isfinite(pool.loans[-1, 0]):
                continue
            if left_over(pool) < SMALL_POOL:
                continue
            real = {
                (target, horizon): actual_sum(whole[pool.cik], target, month, horizon)
                for target in TARGETS
                for horizon in HORIZONS
            }
            if not np.isfinite(list(real.values())).any():
                continue
            for method, forecast in forecaster(snapshot, pool).items():
                for (target, horizon), value in real.items():
                    if np.isfinite(value):
                        expected = float(forecast[target][:horizon].sum())
                        rows.append((pool.cik, month, method, target, horizon, expected, value))
    names = ["cik", "made", "method", "target", "horizon", "forecast", "actual"]
    return pl.DataFrame(rows, schema=names, orient="row")


def on_the_same_windows(rows: pl.DataFrame) -> pl.DataFrame:
    """Keep only windows that every method forecast, so the comparison is fair."""
    keys = ["cik", "made", "target", "horizon"]
    methods = rows["method"].n_unique()
    return rows.filter(pl.len().over(keys) == methods)


def errors(rows: pl.DataFrame, *by: str) -> pl.DataFrame:
    """The size of the errors for each 100 of the real total, and the error of the sum."""
    gap = pl.col("forecast") - pl.col("actual")
    real = pl.col("actual").sum()
    keys = ["target", "horizon", "method", *by]
    return (
        rows.group_by(keys)
        .agg(
            pl.len().alias("windows"),
            pl.col("cik").n_unique().alias("pools"),
            real.alias("actual"),
            gap.abs().sum().alias("error"),
            (100 * gap.abs().sum() / real).alias("error_percent"),
            (100 * gap.sum() / real).alias("bias_percent"),
        )
        .sort(keys)
    )


def load_histories(folder: Path) -> list[History]:
    checks = json.loads((folder / "checks.json").read_text())
    use = {int(cik) for cik, entry in checks.items() if entry["use"]}
    totals = pl.read_parquet(folder / "totals.parquet")
    moves = pl.read_parquet(folder / "moves.parquet")
    return list(read_histories(totals, moves, use))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    parser.add_argument("--out", type=Path, default=Path("work/backtest.parquet"))
    options = parser.parse_args()
    histories = load_histories(options.data)
    last = max(history.last for history in histories)
    first = month_number(month_date(min(h.first for h in histories))) + 12
    rows = run(histories, range(first, last + 1))
    rows.write_parquet(options.out)
    with pl.Config(tbl_rows=60, tbl_cols=12, tbl_width_chars=160):
        print(errors(on_the_same_windows(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
