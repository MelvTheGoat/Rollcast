"""The results page: which method is best, and ranges that use only what was known."""

import numpy as np
import polars as pl
import pytest

from pipeline.results import coverage, known_ranges, markdown, pick_best, split_table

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
    ranges = known_ranges(_rows(4, {"model": 0.2}))
    assert ranges["made"].min() == START + 12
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
        known_ranges(table).filter(second_year).sort(keys).select("low", "high")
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
