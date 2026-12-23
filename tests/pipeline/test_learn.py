import datetime as dt

import numpy as np
import polars as pl
import pytest

from pipeline.learn import (
    EVERY,
    FIRST_TEST_YEAR,
    by_group,
    known_before,
    part_of,
    score,
    table_of_moves,
)
from pipeline.learn import test_months as months_to_test
from pipeline.model_forecast import fit_to_recent
from pipeline.pool_history import month_date, month_number
from tests.pipeline.fixed_pool import fixed_pool


def test_a_model_for_a_year_knows_only_moves_from_before_it() -> None:
    # The newest file in January 2022 is for November 2021. The move from October to November is
    # the last one that is known.
    assert known_before(2022) == dt.date(2021, 11, 1)


def test_every_pool_is_in_one_part() -> None:
    pools = list(range(100, 137))
    parts = [part_of(pools, part, 5) for part in range(5)]
    assert sorted(cik for part in parts for cik in part) == pools
    assert max(map(len, parts)) - min(map(len, parts)) <= 1


def test_forecasts_start_when_there_is_history_and_a_model() -> None:
    first = month_number(dt.date(2018, 6, 1))
    months = list(months_to_test(fixed_pool(1, first, 40)))
    assert month_date(months[0]) >= dt.date(FIRST_TEST_YEAR, 1, 1)
    assert set(np.diff(months)) == {EVERY}
    young = month_number(dt.date(2023, 1, 1))
    assert next(months_to_test(fixed_pool(1, young, 40))) >= young + 5


def test_the_score_is_lower_for_better_chances() -> None:
    rows = pl.DataFrame(
        {"status": [0.0, 0.0, 1.0], "next_status": [0, 1, 1], "weight": [3.0, 1.0, 1.0]}
    )
    moves = table_of_moves(rows, rows)
    assert moves[0].tolist() == pytest.approx([0.75, 0.25, 0, 0, 0, 0, 0])
    even = np.full((3, 7), 1 / 7)
    assert score(moves, rows) < score(even, rows) == pytest.approx(np.log(7))


def test_recoveries_follow_what_came_back_lately() -> None:
    curve = np.zeros(37)
    curve[1:5] = 0.1
    pool = fixed_pool(1, month_number(dt.date(2022, 1, 1)), 24)
    pool.charged_off[:] = 1_000_000
    pool.recovered[:] = 600_000  # the curve says 400,000
    assert fit_to_recent(curve, pool).sum() == pytest.approx(0.6, rel=0.02)
    pool.recovered[-6:] = np.nan
    assert fit_to_recent(curve, pool).sum() == pytest.approx(0.4)
    pool.recovered[:] = 0
    assert fit_to_recent(curve, pool).sum() == pytest.approx(0.4 * 0.4)


def test_defaults_are_counted_for_each_group_of_borrowers() -> None:
    rows = pl.DataFrame(
        {
            "score": [550.0, 550.0, 750.0, None],
            "loan_to_value": [1.2, 1.0, 0.8, None],
            "next_status": [5, 0, 0, 5],
            "weight": [1.0, 10.0, 10.0, 1.0],
        }
    )
    chance = np.zeros((4, 7))
    chance[:, 5] = [0.5, 0.1, 0.01, 0.2]
    found = {group["group"]: (group["expected"], group["real"]) for group in by_group(chance, rows)}
    assert found["all loans"] == (1.8, 2.0)
    assert found["credit score below 600"] == (1.5, 1.0)
    assert found["credit score 720 or more"] == (0.1, 0.0)
    assert found["loan over 110% of the car's value"] == (0.5, 1.0)
