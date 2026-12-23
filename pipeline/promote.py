"""Decide which trained model is used, and keep every used model so that it can come back.

check   compare a newly trained model with the one in use. It must pass every check
accept  use a model. Its files are in a release with the same name
next    from a list of releases, say which model the next forecasts should use
back    use the model from before again, and never take the last one by itself

The file track-record/model.json says which model is in use and which ones were used before.
"""

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.backtest import errors, on_the_same_windows
from pipeline.pool_history import TARGETS
from pipeline.ranges import RANGE, with_past_errors
from pipeline.results import coverage
from pipeline.web import Web

STATE = Path("track-record/model.json")
BUILT_IN = Path("src/rollcast/models/car_loans.json")
RELEASE = "https://github.com/MelvTheGoat/Rollcast/releases/download"
SIMPLE = "last_three_months"
RECENT = 24  # months of forecasts that are compared
WORSE = 1.02  # a new model may be this much worse than the old one, because of luck
INSIDE_AT_LEAST = 100 * RANGE - 5  # percent of the results that must be inside the range
GROUP_LIMIT = 1.35  # expected defaults against real ones, compared with all loans together
FEW_DEFAULTS = 200  # a group with fewer real defaults is not judged
LARGEST_FILE = 2_000_000  # bytes, so that the page still opens fast


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    text: str


def _errors(rows: pl.DataFrame, method: str) -> dict[str, float]:
    """The average error over the horizons, for each target."""
    found = errors(rows.filter(pl.col("method") == method))
    means = found.group_by("target").agg(pl.col("error_percent").mean())
    return dict(means.iter_rows())


def _recent(tests: pl.DataFrame) -> pl.DataFrame:
    rows = with_past_errors(on_the_same_windows(tests))
    return rows.filter(pl.col("made") > pl.col("made").max() - RECENT)


def accuracy(new: pl.DataFrame, old: pl.DataFrame | None) -> list[Check]:
    checks = []
    rows = _recent(new)
    mine, simple = _errors(rows, "model"), _errors(rows, SIMPLE)
    for target in TARGETS:
        text = f"{target}: error {mine[target]:.1f}%, the simple method {simple[target]:.1f}%"
        checks.append(Check("better than the simple method", mine[target] <= simple[target], text))
    if old is None:
        return checks
    # Only forecasts that both models made, so that the months are equally hard.
    keys = ["cik", "made", "target", "horizon"]
    before = _recent(old).filter(pl.col("method") == "model")
    shared = rows.filter(pl.col("method") == "model").join(before, on=keys, how="semi")
    now, then = _errors(shared, "model"), _errors(before.join(shared, on=keys, how="semi"), "model")
    for target in TARGETS:
        text = f"{target}: error {now[target]:.1f}%, the model in use {then[target]:.1f}%"
        checks.append(
            Check("not worse than the model in use", now[target] <= WORSE * then[target], text)
        )
    return checks


def ranges(new: pl.DataFrame) -> list[Check]:
    rows = _recent(new).filter(pl.col("method") == "model")
    found = coverage(rows).group_by("target").agg(pl.col("inside").mean())
    inside = dict(found.iter_rows())
    return [
        Check(
            "the range holds the result",
            inside[target] >= INSIDE_AT_LEAST,
            f"{target}: {inside[target]:.0f}% inside, at least {INSIDE_AT_LEAST:.0f}% is needed",
        )
        for target in TARGETS
    ]


def fairness(groups: list[dict[str, Any]]) -> list[Check]:
    """No group of borrowers may be judged much riskier, or safer, than it is."""
    if not groups:
        return [Check("equally right for each group", False, "there is no test by group")]
    every = next(group for group in groups if group["group"] == "all loans")
    usual = every["expected"] / max(every["real"], 1e-9)
    checks = []
    for group in groups:
        if group is every or group["real"] < FEW_DEFAULTS:
            continue
        ratio = group["expected"] / group["real"] / usual
        checks.append(
            Check(
                "equally right for each group",
                1 / GROUP_LIMIT <= ratio <= GROUP_LIMIT,
                f"{group['group']}: {ratio:.2f} expected defaults for each real one, "
                "compared with all loans",
            )
        )
    return checks


def file_size(path: Path) -> Check:
    size = path.stat().st_size
    text = f"{size / 1e6:.1f} MB, at most {LARGEST_FILE / 1e6:.0f} MB"
    return Check("small enough for a browser", size <= LARGEST_FILE, text)


def newest_groups(models: Path) -> list[dict[str, Any]]:
    """The groups of the newest year that could be tested."""
    for path in sorted(models.glob("moves-*.json"), reverse=True):
        found = json.loads(path.read_text()).get("groups")
        if found:
            return list(found)
    return []


def read_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"current": None, "used": [], "refused": []}
    return dict(json.loads(path.read_text()))


def write_state(path: Path, state: dict[str, Any]) -> None:
    path.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")


def accept(state: dict[str, Any], name: str) -> dict[str, Any]:
    """Use this model from now on, unless somebody went back from it before."""
    if name in state["refused"]:
        raise ValueError(f"{name} was taken out of use before.")
    if name == state["current"]:
        return state
    return state | {"current": name, "used": [*state["used"], name]}


def back(state: dict[str, Any]) -> dict[str, Any]:
    """Use the model from before. The one in use now is refused from now on."""
    if len(state["used"]) < 2:
        raise ValueError("There is no earlier model.")
    *earlier, last = state["used"]
    return state | {
        "current": earlier[-1],
        "used": earlier,
        "refused": [*state["refused"], last],
    }


def newest(names: list[str], state: dict[str, Any]) -> str | None:
    """The newest release with a model that may be used. The names hold the date."""
    allowed = [n for n in names if n.startswith("model-") and n not in state["refused"]]
    best = max(allowed, default=None)
    return best if best and best > (state["current"] or "") else None


def _switch(change: Callable[[dict[str, Any]], dict[str, Any]], state: Path, target: Path) -> None:
    after = change(read_state(state))
    name = after["current"]
    Web("rollcast", per_second=5).save(f"{RELEASE}/{name}/car_loans.json", target)
    write_state(state, after)
    print(f"{name} is in use now")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=["check", "accept", "next", "back"])
    parser.add_argument("--new", type=Path, default=Path("work/learn"))
    parser.add_argument("--old", type=Path, default=Path("work/model"))
    parser.add_argument("--file", type=Path, default=Path("work/learn/car_loans.json"))
    parser.add_argument("--report", type=Path, default=Path("work/learn/checks.json"))
    parser.add_argument("--name", default="")
    parser.add_argument("--state", type=Path, default=STATE)
    parser.add_argument("--built-in", type=Path, default=BUILT_IN)
    options = parser.parse_args()
    if options.job == "accept":
        _switch(lambda state: accept(state, options.name), options.state, options.built_in)
        return 0
    if options.job == "next":
        state = read_state(options.state)
        print(newest(sys.stdin.read().split(), state) or state["current"] or "")
        return 0
    if options.job == "back":
        _switch(back, options.state, options.built_in)
        return 0
    old = options.old / "tests.parquet"
    new = pl.read_parquet(options.new / "tests.parquet")
    checks = [
        *accuracy(new, pl.read_parquet(old) if old.exists() else None),
        *ranges(new),
        *fairness(newest_groups(options.new / "models")),
        file_size(options.file),
    ]
    options.report.write_text(json.dumps([vars(check) for check in checks], indent=1) + "\n")
    for check in checks:
        print("passed" if check.passed else "FAILED", "|", check.name, "|", check.text)
    return 0 if all(check.passed for check in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
