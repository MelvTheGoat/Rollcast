"""The results page: which method is best, and ranges that use only what was known."""

import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from pipeline.ranges import PastErrors, range_factors, widened, with_past_errors
from pipeline.results import (
    _small_part,
    _speed_part,
    _worse_part,
    coverage,
    markdown,
    pick_best,
    split_table,
)
from pipeline.small_books import COLUMNS
from tools.count_minutes import minutes

START = 2020 * 12


def _rows(years: int, error: dict[str, float], pools: int = 40) -> pl.DataFrame:
    """Results of 100 with errors of a known size."""
    random = np.random.default_rng(3)
    rows = []
    for made in range(START, START + years * 12, 3):
        for cik in range(pools):
            for method, size in error.items():
                for target in ("cash", "defaults", "net_losses"):
                    actual = 100 * float(np.exp(random.normal(0, size)))
                    rows.append((cik, made, method, target, 1, 100.0, actual))
    names = ["cik", "made", "method", "target", "horizon", "forecast", "actual"]
    return pl.DataFrame(rows, schema=names, orient="row")


def test_the_method_with_the_smallest_error_is_best() -> None:
    rows = _rows(1, {"model": 0.1, "average_moves": 0.3})
    assert pick_best(rows) == {"cash": "model", "defaults": "model", "net_losses": "model"}


def test_ranges_hold_about_80_percent_and_skip_the_first_year() -> None:
    ranges = with_past_errors(_rows(4, {"model": 0.2}))
    known = ranges.filter(pl.col("low").is_not_null())
    assert known["made"].min() == START + 12
    assert coverage(ranges)["inside"].to_list() == pytest.approx([80, 80, 80], abs=5)


def test_a_range_never_uses_a_result_that_was_not_known_yet() -> None:
    rows = _rows(3, {"model": 0.2})
    changed = rows.with_columns(
        # Results from December on are not public when the next year starts.
        actual=pl.when(pl.col("made") + 2 >= START + 24)
        .then(pl.col("actual") * 50)
        .otherwise(pl.col("actual"))
    )
    keys = ["cik", "made", "target"]
    second_year = pl.col("made").is_between(START + 12, START + 23)
    first, second = (
        with_past_errors(table).filter(second_year).sort(keys).select("forecast", "low", "high")
        for table in (rows, changed)
    )
    assert first.equals(second)


def test_tables_mark_the_best_number() -> None:
    rows = _rows(1, {"model": 0.1, "average_moves": 0.3}).with_columns(lender=pl.lit("Bank"))
    text = split_table(rows, "lender", "Lender", ["model", "average_moves"], 1, str)
    line = text.splitlines()[-1].split("|")
    assert line[1].strip() == "Bank"
    assert line[3].strip().startswith("**")
    assert not line[4].strip().startswith("**")
    assert markdown(["A", "B"], [["1", "2"]]) == "| A | B |\n| --- | ---: |\n| 1 | 2 |"


def test_a_method_that_is_always_too_low_is_corrected() -> None:
    rows = _rows(3, {"average_moves": 0.05}).with_columns(actual=pl.col("actual") * 2)
    found = with_past_errors(rows)
    assert found.filter(pl.col("made") < START + 12)["forecast"].to_list()[0] == 100
    later = found.filter(pl.col("made") >= START + 12)
    assert later["forecast"].mean() == pytest.approx(200, rel=0.03)
    assert later["raw"].unique().to_list() == [100]


def test_ranges_that_were_too_narrow_before_are_made_wider() -> None:
    # Each year the errors double, so the ranges from the years before are too narrow.
    years = [
        _rows(1, {"model": 0.05 * 2**k}).with_columns(pl.col("made") + 12 * k) for k in range(5)
    ]
    found = with_past_errors(pl.concat(years))
    last = found.filter(pl.col("year") == 2024, pl.col("target") == "cash")
    width = (last["high"] - last["low"]).mean()
    step_one = with_past_errors(years[0].vstack(years[1].with_columns(pl.col("made"))))
    first = step_one.filter(pl.col("year") == 2021, pl.col("target") == "cash")
    assert width > 3 * (first["high"] - first["low"]).mean()  # type: ignore[operator]


def test_wider_ranges_never_give_negative_cash_or_defaults() -> None:
    rows = pl.DataFrame(
        {
            "method": ["model"] * 3,
            "target": ["cash", "defaults", "net_losses"],
            "horizon": [1] * 3,
            "forecast": [100.0] * 3,
            "low": [40.0] * 3,
            "high": [150.0] * 3,
        }
    )
    factors = rows.select("method", "target", "horizon", factor=pl.lit(2.0))
    found = widened(rows, factors)
    assert found["low"].to_list() == [0, 0, -20]
    assert found["high"].to_list() == [200] * 3


def test_too_few_results_do_not_change_the_range() -> None:
    rows = with_past_errors(_rows(2, {"model": 0.2}, pools=5))
    assert range_factors(rows).height == 0


def test_the_model_is_not_corrected_twice() -> None:
    rows = _rows(3, {"model": 0.05}).with_columns(actual=pl.col("actual") * 1.1)
    later = with_past_errors(rows).filter(pl.col("made") >= START + 12)
    assert later["forecast"].unique().to_list() == [100]
    assert later["with_correction"].mean() == pytest.approx(110, rel=0.03)
    assert (later["low"] <= 100).all()
    assert (later["high"] > 105).all()


def test_today_uses_the_same_rules_as_the_test_on_past_years() -> None:
    rows = _rows(3, {"model": 0.2, "average_moves": 0.3})
    last = START + 36
    now = rows.filter(pl.col("made") == START).with_columns(made=pl.lit(last, pl.Int64))
    # A month without results that are known yet, so only the older years count.
    found = with_past_errors(pl.concat([rows, now])).filter(pl.col("made") == last)
    past = PastErrors.learn(rows)
    for row in found.to_dicts():
        value, ends = past.apply(row["method"], row["target"], 1, 100.0, 100.0)
        assert value == pytest.approx(row["forecast"])
        assert ends == pytest.approx((row["low"], row["high"]))


def test_groups_where_the_simple_method_is_better_are_listed() -> None:
    rows = []
    for cik, lender, model in ((1, "A", 0.1), (2, "B", 0.5)):
        for method, error in (("model", model), ("last_three_months", 0.2)):
            values = (cik, 24_000, method, "cash", 6, 100 * (1 + error), 100.0, 2000, lender)
            rows.append(values)
    names = ["cik", "made", "method", "target", "horizon", "forecast", "actual", "year", "lender"]
    table = pl.DataFrame(rows, schema=names, orient="row")
    text = "\n".join(_worse_part(table, "model", "last_three_months", None))
    assert "| B | Cash collected | 1 | 50.0% | 20.0% |" in text
    assert "| A |" not in text
    # Both together: 30% against 20%.
    assert "| Year 2000 | Cash collected | 2 | 30.0% | 20.0% |" in text


def test_the_small_books_are_shown_by_size_and_history(tmp_path: Path) -> None:
    rows = [
        (1, 5, 500, 6, method, step, target, value, low, high, *parts, 100.0)
        for method, value, low, high in (
            ("model_40", 90.0, 80.0, 120.0),
            ("model_10", 70.0, None, None),
            ("no_model", 80.0, None, None),
            ("same_rates", 100.0, None, None),
        )
        for parts in ((3.0, 4.0, 0.0, 50.0) if low else (None,) * 4,)
        for step in (1, 2, 4, 6)
        for target in ("cash", "defaults", "net_loss")
    ]
    pl.DataFrame(rows, schema=COLUMNS, orient="row").write_parquet(tmp_path / "small.parquet")
    text = "\n".join(_small_part(tmp_path / "small.parquet"))
    assert "| 500 | 6 | 1 | 10.0% | 20.0% | **0.0%** |" in text
    assert "| 500 | 6 | 100.0% | 100.0% | 100.0% |" in text
    assert "| 10 | 30.0% |" in text
    # A miss of 10 above the forecast, of which 4 comes from the months: 9.17 of a level of 50.
    assert "| 1 | 18.3% (6.5%) |" in text
    assert "| 6 to 12 | 18.3% (9.0%) |" in text


def test_speed_and_machine_time_come_from_files(tmp_path: Path) -> None:
    assert _speed_part(tmp_path) == []
    speed: dict[str, float] = {
        "loans": 100_000,
        "months": 6,
        "rows": 600_000,
        "processor_threads": 4,
    }
    speed |= {"seconds_to_read": 2.4, "seconds_to_result": 22.1}
    (tmp_path / "speed.json").write_text(json.dumps(speed))
    run = {"workflow": "Checks", "day": "2026-12-23", "jobs": 8, "minutes": 1007}
    (tmp_path / "minutes.json").write_text(json.dumps([run]))
    text = "\n".join(_speed_part(tmp_path))
    assert "100,000 loans and 6 months (600,000 rows) takes 2 seconds" in text
    assert "| Checks | 2026-12-23 | 8 | 1,007 |" in text


def test_only_good_jobs_count_as_machine_time() -> None:
    times = {"started_at": "2026-01-01T10:00:00Z", "completed_at": "2026-01-01T10:30:00Z"}
    jobs = [times | {"conclusion": "success"}, times | {"conclusion": "skipped"}]
    assert minutes(jobs) == 30.0
