"""Test the lender tool itself on small books made from public car loans.

A lender with 500 loans and three monthly files knows much less than a pool of 80,000 loans. So we
take a random sample of a pool, write it as a loan file with only the last 3, 6 or 12 months, let
the tool make a forecast, and compare it with what those loans did in the next 12 months. The
built-in model is the one from the start of that year, so it never saw the months of the test.
"""

import argparse
import hashlib
import io
import json
import sys
from collections.abc import Iterator
from dataclasses import astuple, replace
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from pipeline.car_pool import DEFAULT, PAID, REMOVED
from pipeline.learn import FIRST_TEST_YEAR, part_of, pool_files, ship, used_pools
from pipeline.pool_history import month_date, month_number
from pipeline.side_by_side import side_by_side
from rollcast import built_in, forecast, spec
from rollcast.forecast import actual_flows, learn, run_scenario
from rollcast.loans import STEPS_IN_YEAR, CheckedLoans, check_loans
from rollcast.mapping import guess_mapping
from rollcast.moves import Numbers
from rollcast.ranges import past_range
from rollcast.reader import read_table
from rollcast.settings import merge_settings
from rollcast.trees import Trees

SIZES = (500, 5_000, 50_000)
HISTORIES = (3, 6, 12)
AHEAD = 12
BOOKS_FROM_A_POOL = 2
TARGETS = ("cash", "defaults", "net_loss")
# How many loans of each group the built-in model counts for. The tool uses one of them.
WEIGHTS = (10, 40, 160, 640)
NOTHING = (None,) * 6
COLUMNS = {
    "cik": pl.Int64(),
    "month": pl.Int64(),
    "size": pl.Int64(),
    "history": pl.Int64(),
    "method": pl.String(),
    "step": pl.Int64(),
    "target": pl.String(),
    "forecast": pl.Float64(),
    "low": pl.Float64(),
    "high": pl.Float64(),
    # The parts of the range, so that the usual error can be measured.
    "months_low": pl.Float64(),
    "months_high": pl.Float64(),
    "luck": pl.Float64(),
    "level": pl.Float64(),
    "actual": pl.Float64(),
}


def loan_file(facts: pl.DataFrame, months: pl.DataFrame) -> pl.DataFrame:
    """The public data in the columns of our loan file format."""
    fixed = facts.with_columns(rate=pl.col("start_rate") / 12, amount=pl.col("amount") / 100)
    # Some lenders fill in the scheduled payment in odd ways when a loan is late. This is the
    # payment that pays off the loan over its term.
    level = pl.col("amount") * pl.col("rate") / (1 - (1 + pl.col("rate")) ** -pl.col("term"))
    fixed = fixed.select(
        "loan",
        start_date="start",
        original_amount="amount",
        credit_score="score",
        collateral_value=pl.col("vehicle_value") / 100,
        scheduled_payment=pl.when(pl.col("rate") > 0)
        .then(level)
        .otherwise(pl.col("amount") / pl.col("term")),
    )
    left = pl.col("left").forward_fill().over("loan", order_by="month")
    return (
        months.with_columns(left=left)
        .filter((pl.col("left") != REMOVED).fill_null(True))
        .join(fixed, on="loan")
        .select(
            pl.col("loan").alias("loan_id"),
            pl.col("month").dt.month_end().alias("snapshot_date"),
            (pl.col("balance") / 100).alias("balance"),
            pl.col("days_late").fill_null(0).alias("days_late"),
            (pl.col("rate") / 1000).alias("interest_rate"),
            "scheduled_payment",
            pl.col("months_left").fill_null(0).clip(0).alias("months_left"),
            "start_date",
            "original_amount",
            "credit_score",
            "collateral_value",
            pl.lit("car").alias("product_type"),
            pl.when(pl.col("left") == DEFAULT)
            .then(pl.lit("charged off"))
            .when(pl.col("left") == PAID)
            .then(pl.lit("paid off"))
            .otherwise(pl.lit("active"))
            .alias("lender_status"),
            (pl.col("paid") / 100).alias("amount_paid"),
            (pl.col("charged_off") / 100).clip(0).alias("charged_off_amount"),
            (pl.col("recovered") / 100).clip(0).alias("recovered_amount"),
            pl.col("extended").alias("payments_extended"),
        )
    )


def check(book: pl.DataFrame) -> CheckedLoans:
    data = io.BytesIO()
    book.write_parquet(data)
    table = read_table(data.getvalue(), "book.parquet")
    mapping = guess_mapping(table).mapping
    return check_loans(table, mapping, merge_settings({"steps": AHEAD}, "month"))


class _Remembering(Trees):
    """The same trees, but facts that were scored just before are not scored again.

    The test runs the tool with several settings on one book, and the scores do not depend on
    them.
    """

    def scores(self, facts: NDArray[np.float32]) -> Numbers:
        key = (id(self), facts.shape, hashlib.sha256(facts.tobytes()).digest())
        if key not in _SCORES:
            _SCORES[key] = super().scores(facts)
        return _SCORES[key].copy()


_SCORES: dict[tuple[Any, ...], Numbers] = {}


def load_model(path: Path) -> built_in.BuiltIn:
    model = built_in.read("car_loans", json.loads(path.read_text()))
    loan, time = (
        replace(part, trees=_Remembering(**vars(part.trees))) for part in (model.loan, model.time)
    )
    return replace(model, loan=loan, time=time)


def forecasts(checked: CheckedLoans, history: int) -> Iterator[tuple[str, dict[str, Any]]]:
    """The forecast of the tool with several settings. Each value is the forecast, its
    range, and the parts of the range."""
    loans, settings = checked.loans, checked.settings
    if loans is None:
        return
    _SCORES.clear()
    engine = spec.load("engine")
    usual = engine["built_in_weight"]
    base = settings["scenarios"][0]
    a_year = STEPS_IN_YEAR["month"]
    ways: list[tuple[str, dict[str, Any], int]] = [
        *((f"model_{weight}", settings, weight) for weight in WEIGHTS),
        ("no_model", {**settings, "built_in_model": "none"}, usual),
    ]
    for name, mine, weight in ways:
        engine["built_in_weight"] = weight
        learned = learn(loans, mine)
        totals, back = run_scenario(learned, base, mine, AHEAD)
        likely = past_range(learned.book, learned.moves, learned.recovery.curve, AHEAD, 0.8, a_year)
        found: dict[str, Any] = {target: [] for target in TARGETS}
        for t in range(AHEAD):
            failed = totals.defaults[t]
            values = {
                "cash": totals.principal[t] + totals.interest[t] + back[t],
                "recoveries": back[t],
                "defaults": failed,
                "net_loss": failed - back[t],
            }
            for target in TARGETS:
                if likely:
                    parts = astuple(likely.parts(target, t, values))
                    found[target].append(
                        (values[target], *likely.around(target, t, values), *parts)
                    )
                else:
                    found[target].append((values[target], *NOTHING))
        yield name, found
    engine["built_in_weight"] = usual
    past = [actual_flows(loans, None, -k, a_year) for k in range(min(3, history - 1))]
    yield "same_rates", same_rates(past, float(learned.book.balance.sum()))


def same_rates(past: list[dict[str, float]], owed: float) -> dict[str, Any]:
    """A simple method: the last months go on. `past` starts with the newest month.

    Each result keeps its share of the balance, and the balance shrinks as fast as it did.
    """
    opening = sum(flow["opening"] for flow in past)
    if not opening or not past[-1]["opening"]:
        return {target: [(0.0, *NOTHING)] * AHEAD for target in TARGETS}
    shrinks = (owed / past[-1]["opening"]) ** (1 / len(past))
    return {
        target: [
            (sum(flow[target] for flow in past) / opening * owed * shrinks**t, *NOTHING)
            for t in range(AHEAD)
        ]
        for target in TARGETS
    }


def test_months(months: pl.DataFrame, seed: int) -> list[int]:
    """Some report dates with a full year of data before and after them."""
    there = {month_number(day) for day in months["month"].unique().to_list()}
    fits = [
        m
        for m in sorted(there)
        if m >= month_number(month_date(FIRST_TEST_YEAR * 12)) - 1
        and there.issuperset(range(m - max(HISTORIES) + 1, m + AHEAD + 1))
    ]
    random = np.random.default_rng(seed)
    return sorted(random.permutation(fits)[:BOOKS_FROM_A_POOL].tolist())


def test_pool(cik: int, models: Path, files: Path) -> list[tuple[Any, ...]]:
    paths = pool_files(cik, files)
    months = pl.read_parquet(paths[1])
    whole = loan_file(pl.read_parquet(paths[0]), months)
    random = np.random.default_rng(cik)
    rows: list[tuple[Any, ...]] = []
    a_year = STEPS_IN_YEAR["month"]
    for number, month in enumerate(test_months(months, cik)):
        model = load_model(models / f"lender-{(month + 1) // 12}.json")
        built_in.load = lambda name, model=model: model  # type: ignore[assignment]
        # The test looks 12 months ahead, so there is no need to score the whole life of a loan.
        forecast.lifetime_steps = lambda book, settings: AHEAD  # type: ignore[attr-defined]
        date = month_date(month + 1).replace(day=1)
        ends = pl.date_range(
            month_date(month - max(HISTORIES) + 1), month_date(month + AHEAD), "1mo", eager=True
        ).dt.month_end()
        near = whole.filter(pl.col("snapshot_date").is_in(ends.implode()))
        for size in SIZES:
            # One large book says as much about its pool as many small ones.
            if number and size == max(SIZES):
                continue
            for history in HISTORIES:
                part = near.filter(pl.col("snapshot_date") >= month_date(month - history + 1))
                there = part.filter(
                    (pl.col("snapshot_date") < month_date(month - history + 2))
                    & (pl.col("balance") > 0)
                )["loan_id"].sort()
                if there.len() < size:
                    continue
                picked = there.gather(random.permutation(there.len())[:size])
                checked = check(part.filter(pl.col("loan_id").is_in(picked.implode())))
                if checked.loans is None:
                    continue
                known = checked.as_of(ends.filter(ends < date)[-1])
                if known.loans is None:
                    continue
                ids = known.loans.filter(pl.col("period") == 0)["loan_id"]
                real = [
                    actual_flows(checked.loans, ids, t - AHEAD + 1, a_year) for t in range(AHEAD)
                ]
                for method, found in forecasts(known, history):
                    for target in TARGETS:
                        for t, values in enumerate(found[target]):
                            rows.append(
                                (
                                    cik,
                                    month,
                                    size,
                                    history,
                                    method,
                                    t + 1,
                                    target,
                                    *values,
                                    real[t][target],
                                )
                            )
    for path in paths:
        path.unlink()
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=["models", "test"])
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    parser.add_argument("--out", type=Path, default=Path("work/learn"))
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--parts", type=int, default=1)
    options = parser.parse_args()
    models = options.out / "models"
    if options.job == "models":
        for path in sorted(models.glob("trees-2*.json")):
            year = int(path.stem.split("-")[1])
            ship(options.out, year, models / f"lender-{year}.json", learned_payments=False)
        return 0
    files, out = options.out / "files", options.out / "small"
    files.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    ciks = part_of(used_pools(options.data), options.part, options.parts)
    rows: list[tuple[Any, ...]] = []
    for place, found in side_by_side(test_pool, [(cik, models, files) for cik in ciks], 2):
        if isinstance(found, FileNotFoundError):
            print(f"::warning::pool {ciks[place]}: {found}", flush=True)
        elif isinstance(found, BaseException):
            raise found
        else:
            rows += found
            print(ciks[place], len(rows), "results", flush=True)
    pl.DataFrame(rows, schema=COLUMNS, orient="row").write_parquet(out / f"{options.part}.parquet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
