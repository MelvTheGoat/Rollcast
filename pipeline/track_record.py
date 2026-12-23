"""Save forecasts before the results are known, in a way that shows any later change.

Each file holds the fingerprint (SHA-256) of the file before it. Changing an old file breaks the
chain, and a test in CI fails. The date of the commit shows that a forecast came first.
"""

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from pipeline.backtest import HORIZONS, LONGEST, SMALL_POOL, left_over, load_histories
from pipeline.baselines import Snapshot
from pipeline.pool_history import TARGETS, History, month_date, month_number

FOLDER = Path("track-record/forecasts")
START = "0" * 64
OLDEST_DATA = 3  # months. A pool with older data than this has probably ended
RANGE = 0.8  # the real value should be inside the range 80% of the time
ALL_SIZES = -1  # used when a size has no results yet
SIZES = (30.0, 300.0)  # expected defaults that split small, middle and large


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_chain(folder: Path) -> list[str]:
    """Every problem in the chain. An empty list means that no file was changed or removed."""
    problems, before = [], START
    for path in sorted(folder.glob("*.json")):
        if json.loads(path.read_text())["previous_fingerprint"] != before:
            problems.append(f"{path.name} does not follow the file before it")
        before = fingerprint(path)
    return problems


def changed_in_history(folder: Path) -> list[str]:
    """Forecast files that were changed, renamed or deleted after they were first committed."""
    command = ["git", "log", "--diff-filter=MDRT", "--name-only", "--format=", "--", str(folder)]
    done = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603
    return sorted({line for line in done.stdout.splitlines() if line.endswith(".json")})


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
        .group_by("method", "target", "horizon", "group")
        .agg(
            ratio.quantile((1 - RANGE) / 2).alias("low"),
            ratio.median().alias("middle"),
            ratio.quantile((1 + RANGE) / 2).alias("high"),
            pl.len().alias("windows"),
        )
    )


def make(
    histories: list[History], ratios: pl.DataFrame, best: dict[str, str], day: dt.date
) -> dict[str, Any]:
    """Forecasts for each live pool, from the month of this day on."""
    first = month_number(day)
    snapshot = Snapshot(histories, first - 1)
    # Old results can be used only if they were known, and all of ours are from the past.
    spread = {
        (row["method"], row["target"], row["horizon"], row["group"]): row
        for row in ratios.to_dicts()
    }
    unknown = {"low": None, "middle": 1.0, "high": None}

    def past(method: str, target: str, horizon: int, defaults: float) -> dict[str, Any]:
        group = sum(defaults >= size for size in SIZES)
        everyone = spread.get((method, target, horizon, ALL_SIZES), unknown)
        return spread.get((method, target, horizon, group), everyone)

    pools = []
    for pool in sorted(snapshot.pools, key=lambda p: p.cik):
        skip = first - pool.last - 1
        if skip > OLDEST_DATA or left_over(pool) < SMALL_POOL:
            continue
        forecasts = snapshot.forecasts(pool, skip, LONGEST)
        if not forecasts:
            continue
        entry: dict[str, Any] = {
            "cik": pool.cik,
            "lender": pool.lender,
            "data_to": f"{month_date(pool.last):%Y-%m}",
            "balance": round(float(np.nansum(pool.balance[-1]))),
        }
        for target in TARGETS:
            method = best[target] if best[target] in forecasts else "average_moves"
            centred, ranges = {}, []
            for name, found in forecasts.items():
                sums, defaults = np.cumsum(found[target]), np.cumsum(found["defaults"])
                values = []
                for horizon in HORIZONS:
                    ratio = past(name, target, horizon, float(defaults[horizon - 1]))
                    raw = float(sums[horizon - 1])
                    values.append(_short(raw * ratio["middle"]))
                    if name == method:
                        known = ratio["low"] is not None
                        ends = [_short(raw * ratio[end]) for end in ("low", "high") if known]
                        ranges.append(ends or None)
                centred[name] = values
            entry[target] = {
                "method": method,
                "forecast": centred[method],
                "range": ranges,
                "other_methods": {name: v for name, v in centred.items() if name != method},
            }
        pools.append(entry)
    return {"first_month": f"{month_date(first):%Y-%m}", "pools": pools}


def _short(value: float) -> float:
    return round(value) if abs(value) >= 1000 else round(value, 1)


def save(content: dict[str, Any], folder: Path, day: dt.date) -> Path:
    """Add one file to the chain. A file that is already there is never written again."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day.isoformat()}.json"
    others = sorted(folder.glob("*.json"))
    if others and others[-1].name >= path.name:
        raise FileExistsError(f"{others[-1].name} is there already. Old forecasts never change.")
    problems = check_chain(folder)
    if problems:
        raise ValueError("; ".join(problems))
    head = {
        "made_on": day.isoformat(),
        "previous_fingerprint": fingerprint(others[-1]) if others else START,
        "horizons_in_months": list(HORIZONS),
        "about": (
            "Totals from the first month on, for each horizon. Cash and net losses are in US "
            "dollars. Defaults are numbers of loans. See docs/track-record.md."
        ),
        "range": f"{RANGE:.0%} of the results should be inside",
    }
    text = json.dumps(head | content, separators=(",", ":"))
    # One line for each pool keeps the file small and easy to compare.
    path.write_text(text.replace('{"cik"', '\n{"cik"') + "\n")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    jobs = parser.add_subparsers(dest="job", required=True)
    one = jobs.add_parser("save")
    one.add_argument("--data", type=Path, default=Path("work/cars"))
    one.add_argument("--backtest", type=Path, default=Path("work/backtest.parquet"))
    one.add_argument("--results", type=Path, default=Path("track-record/backtest.json"))
    jobs.add_parser("check")
    options = parser.parse_args()
    if options.job == "check":
        problems = check_chain(FOLDER)
        problems += [
            f"{name} was changed after it was saved" for name in changed_in_history(FOLDER)
        ]
        for problem in problems:
            print(f"::error::{problem}")
        return 1 if problems else 0
    best = json.loads(options.results.read_text())["best"]
    ratios = past_ratios(pl.read_parquet(options.backtest))
    day = dt.datetime.now(dt.UTC).date()
    content = make(load_histories(options.data), ratios, best, day)
    path = save(content, FOLDER, day)
    print(f"{path}: {len(content['pools'])} pools, fingerprint {fingerprint(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
