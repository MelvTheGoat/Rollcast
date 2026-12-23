"""The test of the lender tool on small books made from public loans."""

import datetime as dt
import shutil
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from pipeline import small_books
from pipeline.car_pool import DEFAULT, PAID, REMOVED
from pipeline.pool_history import month_number
from rollcast import built_in, forecast

FIRST, COUNT, LOANS = dt.date(2021, 1, 1), 28, 700


@pytest.fixture
def _tidy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The test of a pool changes parts of the tool in its own process. Here they must go back."""
    monkeypatch.setattr(built_in, "load", built_in.load)
    monkeypatch.setattr(forecast, "lifetime_steps", forecast.lifetime_steps)  # type: ignore[attr-defined]
    monkeypatch.setattr(small_books, "SIZES", (300, 500))


@pytest.fixture
def pool(tmp_path: Path) -> Path:
    """Loans that all pay each month. Every 25th is charged off, and every 20th is paid off."""
    random = np.random.default_rng(1)
    facts = pl.DataFrame(
        {
            "loan": np.arange(LOANS, dtype=np.uint32),
            "start": [dt.date(2020, 12, 1)] * LOANS,
            "amount": np.full(LOANS, 1_000_000),
            "term": np.full(LOANS, 60),
            "start_rate": np.full(LOANS, 0.06),
            "score": random.integers(500, 800, LOANS),
            "vehicle_value": np.full(LOANS, 1_200_000),
        }
    )
    rows = []
    for loan in range(LOANS):
        ends = int(random.integers(2, COUNT)) if loan % 25 == 0 or loan % 20 == 0 else COUNT
        for number in range(min(ends + 1, COUNT)):
            balance = 1_000_000 - 15_000 * number
            bad, off = number == ends and loan % 25 == 0, number == ends and loan % 25 != 0
            rows.append(
                {
                    "loan": loan,
                    "month": dt.date(2021 + number // 12, number % 12 + 1, 1),
                    "balance": 0 if bad or off else balance,
                    "paid": balance if off else 0 if bad else 19_333,
                    "charged_off": balance if bad else 0,
                    "recovered": 0,
                    "rate": 6_000,
                    "days_late": 0,
                    "months_left": 60 - number,
                    "extended": 0,
                    "left": DEFAULT if bad else PAID if off else None,
                }
            )
    months = pl.DataFrame(rows).with_columns(pl.col("loan").cast(pl.UInt32))
    facts.write_parquet(tmp_path / "facts-1.parquet")
    months.write_parquet(tmp_path / "months-1.parquet")
    models = tmp_path / "models"
    models.mkdir()
    for year in (2021, 2022, 2023):
        shutil.copy("src/rollcast/models/car_loans.json", models / f"lender-{year}.json")
    return tmp_path


@pytest.mark.usefixtures("_tidy")
def test_books_are_forecast_and_compared_with_the_same_loans(pool: Path) -> None:
    rows = small_books.test_pool(1, pool / "models", pool)
    found = pl.DataFrame(rows, schema=small_books.COLUMNS, orient="row")
    assert set(found["size"]) == {300, 500}
    assert set(found["history"]) == {3, 6, 12}
    methods = {*(f"model_{w}" for w in small_books.WEIGHTS), "no_model", "same_rates"}
    assert set(found["method"]) == methods
    # A year of data is needed before and after the report date.
    assert found["month"].min() >= month_number(FIRST) + 11  # type: ignore[operator]
    assert found["month"].max() <= month_number(FIRST) + COUNT - 13  # type: ignore[operator]
    cash = found.filter(pl.col("target") == "cash", pl.col("size") == 500, pl.col("step") == 1)
    # 500 loans pay about 193 dollars, and one or two pay off about 8,000.
    assert cash["actual"].is_between(80_000, 160_000).all()
    model = cash.filter(pl.col("method") == "model_40")
    assert ((model["forecast"] / model["actual"] - 1).abs() < 0.25).all()
    # Three files are enough for a range, and each range holds its forecast.
    assert set(model["history"]) >= {3}
    assert model.select((pl.col("forecast").is_between("low", "high")).all()).item()
    assert model.filter(pl.col("history") == 12)["low"].is_not_null().all()


def test_loans_that_left_for_another_reason_are_not_in_the_file(pool: Path) -> None:
    facts, months = (pl.read_parquet(pool / f"{name}-1.parquet") for name in ("facts", "months"))
    gone = months.with_columns(
        left=pl.when((pl.col("loan") == 1) & (pl.col("month") >= dt.date(2021, 6, 1)))
        .then(REMOVED)
        .otherwise("left")
    )
    file = small_books.loan_file(facts, gone)
    assert file.filter(pl.col("loan_id") == 1)["snapshot_date"].max() == dt.date(2021, 5, 31)
    bad = file.filter(pl.col("lender_status") == "charged off")
    assert bad["loan_id"].unique().len() == months.filter(left=DEFAULT)["loan"].n_unique()
    one = file.row(0, named=True)
    assert one["interest_rate"] == 6
    assert one["scheduled_payment"] == pytest.approx(193.33, abs=0.01)


def test_the_same_rates_go_on_while_the_balance_shrinks() -> None:
    newest = {"cash": 80.0, "defaults": 8.0, "net_loss": 4.0, "opening": 800.0}
    before = {"cash": 100.0, "defaults": 10.0, "net_loss": 5.0, "opening": 1000.0}
    found = small_books.same_rates([newest, before], owed=640.0)
    assert [value[0] for value in found["cash"][:3]] == pytest.approx([64.0, 51.2, 40.96])
    assert found["defaults"][0][0] == pytest.approx(6.4)
