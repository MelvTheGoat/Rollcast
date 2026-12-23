"""Train the monthly move model and test it on years it never saw.

rows    make training rows and recovery tables for some pools
train   train the model for one test year, with what was known when that year began
test    forecast the pools of that part in every test year
save    put the tests of the model and of the simple methods in one file
ship    write the newest model as the file that comes with Rollcast
"""

import argparse
import datetime as dt
import json
import sys
import urllib.error
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from pipeline.backtest import (
    HORIZONS,
    LONGEST,
    SKIP,
    SMALL_POOL,
    actual_sum,
    left_over,
    load_histories,
    run,
)
from pipeline.model_forecast import RecoveryCurves, fit_to_recent, forecast_pool, recoveries
from pipeline.move_data import month_table, training_rows
from pipeline.move_model import NAMES, Floats, SplitModel, chances, raw_scores, table, train
from pipeline.pool_history import DEFAULT, TARGETS, History, month_date, month_number
from pipeline.ship_model import pack_model, write_model
from pipeline.side_by_side import side_by_side
from pipeline.web import Web
from rollcast.moves import planned_payments
from rollcast.settings import default_settings

RELEASE = "https://github.com/MelvTheGoat/Rollcast/releases/download"
FIRST_TEST_YEAR = 2019  # the filings start in 2017, so there are two years to learn from
EVERY = 2  # months between two forecasts in the test
CALM_LOANS = 6000  # on-time loans of each pool that are moved forward in the test


def part_of(ciks: list[int], part: int, parts: int) -> list[int]:
    """Neighbours in the list are of similar age, so they are spread over the parts."""
    return sorted(ciks)[part::parts]


def read_all(out: Path, name: str) -> pl.DataFrame:
    """A table in one file, or in one file for each pool."""
    whole = out / f"{name}.parquet"
    return pl.read_parquet(whole if whole.exists() else out / name / "*.parquet")


def used_pools(data: Path) -> list[int]:
    checks = json.loads((data / "checks.json").read_text())
    return [int(cik) for cik, entry in checks.items() if entry["use"]]


def pool_files(cik: int, folder: Path) -> tuple[Path, Path]:
    """The facts and the months of a pool, downloaded once."""
    web = Web("rollcast", per_second=5)
    paths = []
    for kind in ("facts", "months"):
        path = folder / f"{kind}-{cik}.parquet"
        if not path.exists():
            try:
                web.save(f"{RELEASE}/car-{kind}/{path.name}", path)
            except urllib.error.HTTPError as error:
                raise FileNotFoundError(f"{path.name} is not in the release: {error}") from None
        paths.append(path)
    return paths[0], paths[1]


def make_rows(cik: int, data: Path, out: Path) -> int:
    facts_path, months_path = pool_files(cik, out / "files")
    months = pl.read_parquet(months_path)
    totals = pl.read_parquet(data / "totals.parquet").filter(pl.col("cik") == cik)
    whole = month_table(pl.read_parquet(facts_path), months, past=True)
    rows = training_rows(whole, seed=cik).with_columns(cik=pl.lit(cik, pl.Int32))
    rows.write_parquet(out / "rows" / f"{cik}.parquet", compression="zstd")
    lender = str(totals["lender"][0])
    middle = pl.read_parquet(facts_path)["score"].median()
    money_by_move(whole).with_columns(
        cik=pl.lit(cik, pl.Int32), middle_score=pl.lit(middle, pl.Float64)
    ).write_parquet(out / "payments" / f"{cik}.parquet")
    recoveries(months, totals).with_columns(
        cik=pl.lit(cik, pl.Int32), lender=pl.lit(lender)
    ).write_parquet(out / "recoveries" / f"{cik}.parquet")
    for path in (facts_path, months_path):
        path.unlink()
    return rows.height


def known_before(year: int) -> dt.date:
    """Moves that start before this day were known when the year began.

    The last known file in January is the one for November, so the last known move is from October
    to November.
    """
    return month_date(month_number(dt.date(year, 1, 1)) - SKIP - 1)


def score(chance: Floats, rows: pl.DataFrame) -> float:
    """The average surprise about what happened (log loss). Lower is better."""
    after, weight = rows["next_status"].to_numpy(), rows["weight"].to_numpy()
    right = np.clip(chance[np.arange(len(after)), after], 1e-9, 1)
    return float((weight * -np.log(right)).sum() / weight.sum())


def table_of_moves(learn: pl.DataFrame, rows: pl.DataFrame) -> Floats:
    """The average moves by status, the same for every loan."""
    sums = np.zeros((5, 7))
    where = (learn["status"].to_numpy().astype(int), learn["next_status"].to_numpy())
    np.add.at(sums, where, learn["weight"].to_numpy())
    shares: Floats = sums / np.maximum(sums.sum(axis=1, keepdims=True), 1e-9)
    place: NDArray[np.int64] = rows["status"].to_numpy().astype(np.int64)
    return np.asarray(shares[place], dtype=np.float64)


def train_year(rows: pl.DataFrame, year: int, out: Path) -> dict[str, Any]:
    """Train on what was known when the year began, and score single moves of that year."""
    out.mkdir(parents=True, exist_ok=True)
    learn = rows.filter(pl.col("moved_from") < known_before(year))
    model = train(learn)
    SplitModel(model).save(out / f"trees-{year}.json")
    pack_model(SplitModel(model))  # stops here if the parts cannot be taken apart
    result: dict[str, Any] = {"year": year, "rows": learn.height}
    # The forecast date and the move are both in the test year or later.
    later = rows.filter(
        (pl.col("month") >= known_before(year)) & (pl.col("moved_from").dt.year() == year)
    )
    if later.height > 1000:
        free = train(learn, split=False)
        values = table(later)
        result |= {
            "tested_rows": later.height,
            "score_table_of_moves": score(table_of_moves(learn, later), later),
            "score_split": score(chances(raw_scores(model, values)), later),
            "score_free": score(chances(raw_scores(free, values)), later),
        }
    gains = model.get_score(importance_type="total_gain")
    gain = np.array([gains.get(name, 0.0) for name in NAMES], dtype=float)
    result["importance"] = {
        name: round(float(value), 4)
        for name, value in sorted(zip(NAMES, gain / gain.sum(), strict=True), key=lambda x: -x[1])
    }
    (out / f"moves-{year}.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


def test_months(history: History) -> Iterator[int]:
    """Months in which a forecast is made and can be scored later."""
    for made in range(month_number(dt.date(FIRST_TEST_YEAR, 1, 1)), history.last + 1):
        if made % EVERY == 0 and history.first + 3 <= made - SKIP - 1:
            yield made


def test_pool(history: History, data: Path, models: Path, files: Path) -> list[tuple[Any, ...]]:
    months = list(test_months(history))
    if not months:
        return []
    facts_path, months_path = pool_files(history.cik, files)
    whole = month_table(pl.read_parquet(facts_path), pl.read_parquet(months_path))
    back = read_all(models.parent, "recoveries")
    loaded: dict[int, SplitModel] = {}
    rows = []
    for made in months:
        newest = made - SKIP - 1
        known = history.until(newest)
        if not np.isfinite(known.loans[-1, 0]) or left_over(known) < SMALL_POOL:
            continue
        year = month_date(made).year
        if year not in loaded:
            loaded = {year: SplitModel.load(models / f"trees-{year}.json")}
        found = forecast_pool(
            loaded[year],
            whole,
            newest,
            SKIP,
            LONGEST,
            np.nan_to_num(known.charged_off),
            fit_to_recent(RecoveryCurves.known_in(back, newest).of(history.lender), known),
            CALM_LOANS,
        )
        if found is None:
            continue
        for target in TARGETS:
            for horizon in HORIZONS:
                real = actual_sum(history, target, made, horizon)
                if np.isfinite(real):
                    expected = float(found[target][:horizon].sum())
                    rows.append((history.cik, made, "model", target, horizon, expected, real))
    for path in (facts_path, months_path):
        path.unlink()
    return rows


def save(data: Path, out: Path) -> None:
    """The model and the simple methods, for the same pools and months."""
    model = pl.read_parquet(out / "tests" / "*.parquet")
    made = model["made"].unique().sort().to_list()
    simple_methods = run(load_histories(data), made)
    pl.concat([model, simple_methods]).write_parquet(out / "tests.parquet")
    for name in ("recoveries", "payments", "small"):
        pl.read_parquet(out / name / "*.parquet").write_parquet(out / f"{name}.parquet")


def money_by_move(whole: pl.DataFrame) -> pl.DataFrame:
    """What was paid and what was due, for each kind of move."""
    known = pl.col("next_paid").is_not_null() & (pl.col("payment") > 0)
    return (
        whole.filter(known & pl.col("next_status").is_between(0, 5))
        .group_by("status", "next_status")
        .agg(
            pl.col("next_paid").sum().alias("paid"),
            pl.col("payment").cast(pl.Float64).sum().alias("due"),
        )
    )


def ship(out: Path, year: int, path: Path, learned_payments: bool = True) -> None:
    """The model with what is needed to turn moves into money.

    What is learned about payments comes from all years. A test on past months must do without.
    """
    model = SplitModel.load(out / "models" / f"trees-{year}.json")
    payments = planned_payments(default_settings("month"))
    money = read_all(out, "payments")
    # The middle pool, so that one lender with odd numbers cannot change the result.
    ratio = (pl.col("paid") / pl.col("due")).clip(0, 6)
    enough = money.filter(pl.col("due") > 10_000).group_by("status", "next_status")
    learned = enough.agg(ratio.median()) if learned_payments else enough.agg(ratio.median()).clear()
    for start, end, share in learned.iter_rows():
        # Moves that skip a month are mistakes in the files, so they keep the plain rule.
        if end <= start + 1 or end == DEFAULT:
            payments[start, end] = share
    newest = month_number(known_before(year))
    curve = RecoveryCurves.known_in(read_all(out, "recoveries"), newest).of("")
    write_model(
        path,
        {
            "name": "car loans",
            "learned_from": "US car loans",
            "trained_to": f"{month_date(newest):%Y-%m}",
            "words": ["auto", "autos", "automobile", "car", "cars", "truck", "vehicle", "vehicles"],
            "payments": [[round(float(x), 5) for x in row] for row in payments],
            "recovery": [round(float(x), 5) for x in curve],
            **pack_model(model),
        },
    )


def _each(function: Any, ciks: list[int], values: Any, workers: int) -> Iterator[Any]:
    """Run the pools side by side in new processes. A missing file stops only its own pool."""
    for place, found in side_by_side(function, [values(cik) for cik in ciks], workers):
        if isinstance(found, FileNotFoundError):
            print(f"::warning::pool {ciks[place]}: {found}", flush=True)
        elif isinstance(found, BaseException):
            raise found
        else:
            yield found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=["rows", "train", "test", "save", "ship"])
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    parser.add_argument("--out", type=Path, default=Path("work/learn"))
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--parts", type=int, default=1)
    parser.add_argument("--year", type=int, default=FIRST_TEST_YEAR)
    parser.add_argument("--model", type=Path, default=Path("src/rollcast/models/car_loans.json"))
    options = parser.parse_args()
    data, out = options.data, options.out
    if options.job == "train":
        rows = pl.read_parquet(out / "rows" / "*.parquet")
        print(json.dumps(train_year(rows, options.year, out / "models"), indent=1))
        return 0
    if options.job == "ship":
        ship(out, options.year, options.model)
        return 0
    if options.job == "save":
        save(data, out)
        return 0
    ciks = part_of(used_pools(data), options.part, options.parts)
    if options.job == "rows":
        for name in ("rows", "recoveries", "payments", "files"):
            (out / name).mkdir(parents=True, exist_ok=True)
        done = sum(_each(make_rows, ciks, lambda cik: (cik, data, out), 3))
        print(f"{len(ciks)} pools gave {done} rows")
        return 0
    histories = {history.cik: history for history in load_histories(data)}
    results: list[tuple[Any, ...]] = []
    mine = [cik for cik in ciks if cik in histories]
    models, files = out / "models", out / "files"
    for part in _each(test_pool, mine, lambda c: (histories[c], data, models, files), 2):
        results += part
        print(len(results), "results", flush=True)
    names = ["cik", "made", "method", "target", "horizon", "forecast", "actual"]
    (out / "tests").mkdir(parents=True, exist_ok=True)
    pl.DataFrame(results, schema=names, orient="row").write_parquet(
        out / "tests" / f"{options.part}.parquet"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
