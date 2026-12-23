"""Write the public files behind the track record pages.

scores/<day>.json    what really happened, for each saved forecast of that day
summary.json         how good the saved forecasts were so far, and the test on past months
pools/index.json     all pools with their state and the newest forecast
pools/<number>.json  one pool: its months, its saved forecasts, and the test on its past
misses.json          the forecasts that were most wrong, and what changed in those months

Saved forecasts are only read here. They never change.
"""

import argparse
import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from pipeline.backtest import HORIZONS, actual_sum, errors, load_histories, on_the_same_windows
from pipeline.pool_history import TARGETS, History, month_date, month_number
from pipeline.ranges import with_past_errors
from pipeline.results import coverage
from pipeline.track_record import FOLDER, fingerprint

OUT = Path("track-record")
SIMPLE = "last_three_months"  # the strongest simple method in the test
TEST_HORIZON = 6
MISSES = 15  # shown for each target
BEFORE = 6  # months before the forecast that the missed months are compared with
CLEAR = 1.15  # a cause must have changed by this factor
Floats = NDArray[np.float64]


def number_of(month: str) -> int:
    return int(month[:4]) * 12 + int(month[5:7]) - 1


def name_of(month: int) -> str:
    return f"{month_date(month):%Y-%m}"


def rounded(value: float | None) -> float | None:
    """Whole numbers for large values, one decimal for small ones, and nothing for unknown ones."""
    if value is None or not np.isfinite(value):
        return None
    return round(value) if abs(value) >= 100 else round(value, 1)


def write_json(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, separators=(",", ":")) + "\n", encoding="utf-8")


def score_file(path: Path, histories: dict[int, History]) -> dict[str, Any]:
    """The results of one day of forecasts, as far as they are known."""
    saved = json.loads(path.read_text())
    first = number_of(saved["first_month"])
    pools = []
    for pool in saved["pools"]:
        history = histories.get(pool["cik"])
        actual = {
            target: [
                rounded(actual_sum(history, target, first, horizon)) if history else None
                for horizon in HORIZONS
            ]
            for target in TARGETS
        }
        if any(value is not None for values in actual.values() for value in values):
            pools.append({"cik": pool["cik"], **actual})
    return {
        "made_on": saved["made_on"],
        "fingerprint_of_forecasts": fingerprint(path),
        "first_month": saved["first_month"],
        "horizons_in_months": list(HORIZONS),
        "about": "What really happened, in the order of the horizons. Null means not known yet.",
        "pools": pools,
    }


@dataclass(frozen=True)
class Miss:
    """One forecast and what happened."""

    cik: int
    first: int
    target: str
    horizon: int
    forecast: float
    low: float | None
    high: float | None
    actual: float

    @property
    def error(self) -> float:
        return self.actual - self.forecast


def simple_one(target: dict[str, Any]) -> str:
    """The simple method that a saved forecast is compared with."""
    return next(name for name in (SIMPLE, "average_moves") if name in target["other_methods"])


def saved_forecasts(
    folder: Path, scores: dict[str, dict[str, Any]]
) -> dict[int, list[dict[str, Any]]]:
    """For each pool, every saved forecast next to the result, the newest first."""
    found: dict[int, list[dict[str, Any]]] = {}
    for path in sorted(folder.glob("*.json"), reverse=True):
        saved = json.loads(path.read_text())
        results = {pool["cik"]: pool for pool in scores[path.name]["pools"]}
        for pool in saved["pools"]:
            entry = {key: saved[key] for key in ("made_on", "first_month")}
            entry["data_to"] = pool["data_to"]
            for target in TARGETS:
                mine = pool[target]
                simple = simple_one(mine)
                entry[target] = {
                    "method": mine["method"],
                    "forecast": mine["forecast"],
                    "range": mine["range"],
                    "simple_method": simple,
                    "simple_forecast": mine["other_methods"][simple],
                    "actual": results.get(pool["cik"], {}).get(target, [None] * len(HORIZONS)),
                }
            found.setdefault(pool["cik"], []).append(entry)
    return found


def as_rows(forecasts: dict[int, list[dict[str, Any]]]) -> pl.DataFrame:
    """The saved forecasts that have a result, as one row for each method, target and horizon."""
    rows = []
    for cik, entries in forecasts.items():
        for entry in entries:
            for target in TARGETS:
                mine = entry[target]
                for place, horizon in enumerate(HORIZONS):
                    if mine["actual"][place] is None:
                        continue
                    low, high = mine["range"][place] or (None, None)
                    common = (cik, number_of(entry["first_month"]), target, horizon)
                    result = mine["actual"][place]
                    rows.append((*common, "ours", mine["forecast"][place], low, high, result))
                    other = mine["simple_forecast"][place]
                    rows.append((*common, "simple", other, None, None, result))
    schema = {"cik": pl.Int64, "made": pl.Int64, "target": pl.String, "horizon": pl.Int64}
    numbers = dict.fromkeys(("forecast", "low", "high", "actual"), pl.Float64)
    return pl.DataFrame(rows, schema | {"method": pl.String} | numbers, orient="row")


def overall(rows: pl.DataFrame) -> list[dict[str, Any]]:
    """Errors and ranges for each target and horizon. "rows" has the methods ours and simple."""
    if rows.is_empty():
        return []
    keys = ["target", "horizon"]
    found = errors(rows).select(*keys, "method", "windows", "error_percent")
    ours, simple = (found.filter(pl.col("method") == name) for name in ("ours", "simple"))
    inside = coverage(rows.filter(pl.col("method") == "ours", pl.col("low").is_not_null()))
    joined = ours.join(simple, on=keys, suffix="_simple").join(inside, on=keys, how="left")
    order = {target: place for place, target in enumerate(TARGETS)}
    table = [
        {
            "target": row["target"],
            "horizon_in_months": row["horizon"],
            "forecasts": row["windows"],
            "error_percent": round(row["error_percent"], 1),
            "simple_error_percent": round(row["error_percent_simple"], 1),
            "inside_range_percent": None if row["inside"] is None else round(row["inside"], 1),
        }
        for row in joined.to_dicts()
    ]
    return sorted(table, key=lambda row: (order[row["target"]], row["horizon_in_months"]))


def as_misses(rows: pl.DataFrame) -> Iterator[Miss]:
    for row in rows.filter(pl.col("method") == "ours").to_dicts():
        yield Miss(
            cik=row["cik"],
            first=row["made"],
            target=row["target"],
            horizon=row["horizon"],
            forecast=row["forecast"],
            low=row["low"],
            high=row["high"],
            actual=row["actual"],
        )


def biggest(results: Iterator[Miss]) -> list[Miss]:
    """The largest errors in money or loans. Each pool is shown once for each target."""
    worst: dict[tuple[str, int], Miss] = {}
    for miss in results:
        if miss.horizon != TEST_HORIZON:
            continue
        key = (miss.target, miss.cik)
        if key not in worst or abs(miss.error) > abs(worst[key].error):
            worst[key] = miss
    found = []
    for target in TARGETS:
        mine = [miss for (name, _), miss in worst.items() if name == target]
        found += sorted(mine, key=lambda miss: -abs(miss.error))[:MISSES]
    return found


@dataclass(frozen=True)
class Cause:
    text: str
    before: float
    now: float
    more_is: dict[str, int]  # for each target: 1 if a higher value raises it, or -1

    def factor(self, target: str, error: float) -> float:
        """How much the change explains, as a factor. Below 1 it points the other way."""
        way = self.more_is.get(target, 0)
        if way == 0 or min(self.before, self.now) <= 0:
            return 0.0
        change = self.now / self.before
        return change if (way > 0) == (error > 0) else 1 / change


def _share(top: Floats, bottom: Floats) -> float:
    fine = np.isfinite(top) & np.isfinite(bottom)
    total = bottom[fine].sum()
    return float(top[fine].sum() / total) if total > 0 else 0.0


def causes(history: History, totals: pl.DataFrame, miss: Miss) -> list[str]:
    """Up to three things that changed in the missed months, with the clearest one first.

    They are facts from the lender's own files. They say what changed, not why.
    """
    start = month_number(totals["month"].min())  # type: ignore[arg-type]
    size = history.months
    place = np.array([month_number(day) for day in totals["month"]]) - start

    def column(name: str) -> Floats:
        full = np.full(size, np.nan)
        full[place] = totals[name].cast(pl.Float64).to_numpy()
        return full

    begin = miss.first - history.first
    now, before = slice(begin, begin + miss.horizon), slice(max(0, begin - 2 - BEFORE), begin - 2)
    loans = history.loans.sum(axis=1)
    late = history.loans[:, 2:].sum(axis=1)
    failed, lost = history.actual["defaults"], history.charged_off
    gone = column("paid_off") + np.nan_to_num(column("gone_paid_loans"))
    percent = "{:.2%}"
    kinds: list[tuple[str, str, Floats, Floats, dict[str, int]]] = [
        (
            "Loans that failed in a month",
            percent,
            failed,
            loans,
            {"defaults": 1, "net_losses": 1, "cash": -1},
        ),
        ("Money lost with each failed loan", "{:,.0f} USD", lost, failed, {"net_losses": 1}),
        (
            "Money that came back, for each 1 USD charged off",
            "{:.2f} USD",
            history.recovered,
            lost,
            {"net_losses": -1},
        ),
        ("Loans paid off in a month", percent, gone, loans, {"cash": 1, "defaults": -1}),
        ("Loans 60 or more days late", percent, late, loans, {"defaults": 1, "net_losses": 1}),
        (
            "Cash for each 1 USD of planned payments",
            "{:.2f} USD",
            history.actual["cash"],
            column("scheduled"),
            {"cash": 1},
        ),
    ]
    found = []
    for title, form, top, bottom, more_is in kinds:
        cause = Cause(
            title, _share(top[before], bottom[before]), _share(top[now], bottom[now]), more_is
        )
        factor = cause.factor(miss.target, miss.error)
        if factor >= CLEAR:
            text = f"{title}: {form.format(cause.now)}, against {form.format(cause.before)} before."
            found.append((factor, text))
    return [text for _, text in sorted(found, reverse=True)[:3]]


def pool_file(
    history: History,
    about: dict[str, Any],
    state: str,
    saved: list[dict[str, Any]],
    test: pl.DataFrame,
) -> dict[str, Any]:
    """The months of a pool and, for each past forecast of the test, forecast and result."""
    loans = history.loans.sum(axis=1)
    late = history.loans[:, 2:].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        late_percent = 100 * late / loans
    keys = ["made", "target"]
    test = test.filter(pl.col("horizon") == TEST_HORIZON)
    simple = test.filter(pl.col("method") == "simple").select(*keys, simple_method="forecast")
    both = test.filter(pl.col("method") == "ours").join(simple, on=keys, how="left").sort("made")
    tested = {}
    for target in TARGETS:
        mine = both.filter(pl.col("target") == target)
        tested[target] = {
            "first_month": [name_of(made) for made in mine["made"]],
            **{
                name: [rounded(value) for value in mine[name]]
                for name in ("forecast", "low", "high", "simple_method", "actual")
            },
        }
    return {
        "cik": history.cik,
        "name": about["name"],
        "lender": about["lender"],
        "state": state,
        "loans_at_start": about["loans"],
        "months": [name_of(history.first + k) for k in range(history.months)],
        "balance": [rounded(value) for value in history.balance.sum(axis=1)],
        "late_60_percent": [None if np.isnan(v) else round(float(v), 2) for v in late_percent],
        **{target: [rounded(value) for value in history.actual[target]] for target in TARGETS},
        "saved_forecasts": saved,
        "test": {"horizon_in_months": TEST_HORIZON, **tested},
    }


def test_rows(tests: pl.DataFrame) -> pl.DataFrame:
    """The model's forecasts for past months with their ranges, and those of the simple method."""
    rows = with_past_errors(on_the_same_windows(tests))
    names = {"model": "ours", SIMPLE: "simple"}
    return (
        rows.filter(pl.col("method").is_in(list(names)))
        .with_columns(pl.col("method").replace(names))
        .sort("cik", "made", "target", "horizon")
    )


def publish(data: Path, tests: pl.DataFrame, forecasts: Path, out: Path) -> None:
    pools = json.loads((data / "pools.json").read_text())
    checks = json.loads((data / "checks.json").read_text())
    whole = pl.read_parquet(data / "totals.parquet").sort("cik", "month")
    totals = {
        int(str(key[0])): part for key, part in whole.partition_by("cik", as_dict=True).items()
    }
    histories = {history.cik: history for history in load_histories(data)}
    scores = {path.name: score_file(path, histories) for path in sorted(forecasts.glob("*.json"))}
    for name, content in scores.items():
        write_json(out / "scores" / name, content)
    newest = json.loads(max(forecasts.glob("*.json")).read_text())
    live = {pool["cik"]: pool for pool in newest["pools"]}

    saved = saved_forecasts(forecasts, scores)
    live_rows = as_rows(saved)
    # A pool can fail a new check later. Then its old tests do not count either.
    rows = test_rows(tests.filter(pl.col("cik").is_in(list(histories))))
    by_pool = {int(str(k[0])): part for k, part in rows.partition_by("cik", as_dict=True).items()}
    index = []
    for key, about in sorted(pools.items(), key=lambda item: item[1]["name"].lower()):
        cik = int(key)
        history = histories.get(cik)
        state = "live" if cik in live else "ended" if history else "left out"
        entry = {
            "cik": cik,
            "name": about["name"],
            "lender": about["lender"],
            "state": state,
            "first_month": about["first_month"],
            "last_month": about["last_month"],
        }
        if history is None:
            index.append(
                entry | {"reasons": checks.get(key, {}).get("reasons", ["only one month"])}
            )
            continue
        if cik in live:
            entry["balance"] = live[cik]["balance"]
            for target in TARGETS:
                mine = live[cik][target]
                entry[target] = {"forecast": mine["forecast"][-1], "range": mine["range"][-1]}
        index.append(entry)
        content = pool_file(
            history, about, state, saved.get(cik, []), by_pool.get(cik, rows.clear())
        )
        write_json(out / "pools" / f"{cik}.json", content)
    write_json(
        out / "summary.json",
        {
            "about": "The error is the sum of all errors for each 100 of the real total. 'saved' "
            "are the public forecasts that have a result. 'test' is the test on past months.",
            "days": [scores[name]["made_on"] for name in scores],
            "live_pools": len(live),
            "simple_method": SIMPLE,
            "saved": overall(live_rows),
            "test": overall(rows),
        },
    )
    write_json(
        out / "pools" / "index.json",
        {
            "forecasts_made_on": newest["made_on"],
            "forecast_first_month": newest["first_month"],
            "about": "The forecasts here are totals for 12 months.",
            "pools": index,
        },
    )

    def shown(results: pl.DataFrame) -> list[dict[str, Any]]:
        return [
            {
                "cik": miss.cik,
                "name": pools[str(miss.cik)]["name"],
                "lender": pools[str(miss.cik)]["lender"],
                "target": miss.target,
                "first_month": name_of(miss.first),
                "horizon_in_months": miss.horizon,
                "forecast": rounded(miss.forecast),
                "low": rounded(miss.low),
                "high": rounded(miss.high),
                "actual": rounded(miss.actual),
                "what_changed": causes(histories[miss.cik], totals[miss.cik], miss),
            }
            for miss in biggest(as_misses(results))
        ]

    write_json(
        out / "misses.json",
        {
            "about": "The largest errors over six months. 'saved' are public forecasts that were "
            "saved before. 'test' are from the test on past months.",
            "saved": shown(live_rows),
            "test": shown(rows),
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    parser.add_argument("--tests", type=Path, default=Path("work/learn/tests.parquet"))
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args()
    publish(options.data, pl.read_parquet(options.tests), FOLDER, options.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
