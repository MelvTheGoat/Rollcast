"""The public files of the track record, made from two small pools."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from pipeline import publish
from pipeline.publish import Miss, as_misses, as_rows, biggest, causes, overall, saved_forecasts
from tests.pipeline.fixed_pool import fixed_pool

FIRST = 2024 * 12
TARGET: dict[str, Any] = {
    "method": "last_three_months",
    "forecast": [100, 300, 600, 1200],
    "range": [[90, 110], [250, 350], None, [1000, 1500]],
    "other_methods": {"average_moves": [80, 240, 500, 900], "loss_curve": [1, 2, 3, 4]},
}


@pytest.fixture
def forecasts(tmp_path: Path) -> Path:
    pool = {"cik": 1, "lender": "Test", "data_to": "2024-10", "balance": 5}
    targets = {"cash": TARGET, "defaults": TARGET, "net_losses": TARGET}
    content = {"made_on": "2024-12-20", "first_month": "2024-12", "pools": [pool | targets]}
    folder = tmp_path / "forecasts"
    folder.mkdir()
    (folder / "2024-12-20.json").write_text(json.dumps(content))
    return folder


def test_results_are_added_only_when_every_month_is_known(forecasts: Path) -> None:
    pool = fixed_pool(1, FIRST, 14)  # January 2024 to February 2025
    pool.actual["cash"][:] = 120.0
    before = (forecasts / "2024-12-20.json").read_bytes()
    scores = {"2024-12-20.json": publish.score_file(forecasts / "2024-12-20.json", {1: pool})}
    entry = scores["2024-12-20.json"]["pools"][0]
    # December to February are known: one and three months, but not six.
    assert entry["cash"] == [120, 360, None, None]
    assert (forecasts / "2024-12-20.json").read_bytes() == before

    saved = saved_forecasts(forecasts, scores)[1]
    assert saved[0]["cash"]["simple_method"] == "average_moves"
    rows = as_rows({1: saved})
    cash = [row for row in overall(rows) if row["target"] == "cash"]
    assert [row["horizon_in_months"] for row in cash] == [1, 3]
    assert cash[0]["error_percent"] == pytest.approx(100 * 20 / 120, abs=0.05)
    assert cash[0]["simple_error_percent"] == pytest.approx(100 * 40 / 120, abs=0.05)
    assert cash[0]["inside_range_percent"] == 0
    # No six months are known, so there is no miss to show yet.
    assert biggest(as_misses(rows)) == []


def test_without_results_the_tables_are_empty(forecasts: Path) -> None:
    pool = fixed_pool(1, FIRST, 10)
    scores = {"2024-12-20.json": publish.score_file(forecasts / "2024-12-20.json", {1: pool})}
    assert scores["2024-12-20.json"]["pools"] == []
    assert overall(as_rows(saved_forecasts(forecasts, scores))) == []


def test_each_pool_is_shown_once_with_its_largest_error() -> None:
    def miss(cik: int, first: int, actual: float) -> Miss:
        return Miss(cik, first, "cash", 6, 100, 50, 150, actual)

    found = biggest(iter([miss(1, 5, 130), miss(1, 6, 20), miss(2, 5, 400)]))
    assert [(m.cik, m.actual) for m in found] == [(2, 400), (1, 20)]


def test_the_causes_are_the_numbers_that_changed() -> None:
    pool = fixed_pool(1, FIRST, 24)
    # From month 12 on, three times as many loans fail. Each costs the same as before.
    pool.loans[:] = [1000, 0, 0, 0, 0]
    pool.actual["defaults"][:] = 2.0
    pool.charged_off[:] = 20_000.0
    pool.recovered[:] = 10_000.0
    pool.actual["defaults"][12:] = 6.0
    pool.charged_off[12:] = 60_000.0
    pool.recovered[12:] = 30_000.0
    totals = pl.DataFrame(
        {
            "month": pl.date_range(pl.date(2024, 1, 1), pl.date(2025, 12, 1), "1mo", eager=True),
            "paid_off": np.full(24, 5.0),
            "gone_paid_loans": np.zeros(24),
            "scheduled": np.full(24, 100.0),
        }
    )
    more = Miss(1, FIRST + 12, "net_losses", 6, 60_000, None, None, 180_000)
    text = "Loans that failed in a month: 0.60%, against 0.20% before."
    assert causes(pool, totals, more) == [text]
    # The same change does not explain losses that were lower than forecast.
    less = Miss(1, FIRST + 12, "net_losses", 6, 300_000, None, None, 180_000)
    assert causes(pool, totals, less) == []
