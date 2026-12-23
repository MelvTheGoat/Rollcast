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
from numpy.typing import NDArray

from pipeline.backtest import HORIZONS, LONGEST, SMALL_POOL, left_over, load_histories
from pipeline.baselines import Snapshot
from pipeline.pool_history import TARGETS, History, month_date, month_number
from pipeline.ranges import RANGE, PastErrors

FOLDER = Path("track-record/forecasts")
START = "0" * 64
OLDEST_DATA = 3  # months. A pool with older data than this has probably ended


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


def make(
    histories: list[History],
    tests: pl.DataFrame,
    best: dict[str, str],
    day: dt.date,
    model: dict[int, dict[str, NDArray[np.float64]]] | None = None,
) -> dict[str, Any]:
    """Forecasts for each live pool, from the month of this day on.

    "tests" are the forecasts for past months with their results. "model" holds what the model
    says for each pool, for each target and month.
    """
    first = month_number(day)
    snapshot = Snapshot(histories, first - 1)
    # Old results can be used only if they were known, and all of ours are from the past.
    past = PastErrors.learn(tests)
    pools = []
    for pool in sorted(snapshot.pools, key=lambda p: p.cik):
        skip = first - pool.last - 1
        if skip > OLDEST_DATA or left_over(pool) < SMALL_POOL:
            continue
        forecasts = snapshot.forecasts(pool, skip, LONGEST)
        if model and pool.cik in model:
            forecasts["model"] = model[pool.cik]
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
            centred: dict[str, list[float]] = {}
            ranges: list[list[float] | None] = []
            for name, found in forecasts.items():
                sums, defaults = np.cumsum(found[target]), np.cumsum(found["defaults"])
                values = []
                for horizon in HORIZONS:
                    value, ends = past.apply(
                        name,
                        target,
                        horizon,
                        float(sums[horizon - 1]),
                        float(defaults[horizon - 1]),
                    )
                    values.append(_short(value))
                    if name == method:
                        ranges.append([_short(end) for end in ends] if ends else None)
                centred[name] = values
            entry[target] = {
                "method": method,
                "forecast": centred[method],
                "range": ranges,
                "other_methods": {name: v for name, v in centred.items() if name != method},
            }
        pools.append(entry)
    return {"first_month": f"{month_date(first):%Y-%m}", "pools": pools}


def read_model(folder: Path) -> dict[int, dict[str, NDArray[np.float64]]]:
    """What "learn live" wrote, for all its parts."""
    return {
        int(cik): {target: np.array(values) for target, values in found.items()}
        for path in sorted(folder.glob("*.json"))
        for cik, found in json.loads(path.read_text()).items()
    }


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
    one.add_argument("--again", action="store_true", help="save a second forecast this month")
    one.add_argument("--results", type=Path, default=Path("track-record/backtest.json"))
    one.add_argument("--model", type=Path, help="folder with the forecasts of the model")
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
    tests = pl.read_parquet(options.backtest)
    day = dt.datetime.now(dt.UTC).date()
    if list(FOLDER.glob(f"{day:%Y-%m}-*.json")) and not options.again:
        print("There is a forecast for this month already.")
        return 0
    model = read_model(options.model) if options.model else None
    content = make(load_histories(options.data), tests, best, day, model)
    path = save(content, FOLDER, day)
    print(f"{path}: {len(content['pools'])} pools, fingerprint {fingerprint(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
