"""The small business model, tested on made-up loans with known chances."""

import datetime as dt

import numpy as np
import polars as pl
import pytest

from pipeline.small_business_model import (
    AGES,
    LEFT,
    add_to_scores,
    as_trees,
    by_age,
    lives,
    unemployment_effect,
)
from rollcast.moves import DEFAULT, OPEN, PAID_OFF
from rollcast.trees import STATUSES, Trees

LAST = dt.date(2019, 12, 1)
MOVES = np.array(
    [
        [0.96, 0.02, 0, 0, 0, 0.001, 0.019],
        [0.4, 0.3, 0.27, 0, 0, 0.01, 0.02],
        [0.2, 0.2, 0.2, 0.34, 0, 0.05, 0.01],
        [0.1, 0.1, 0.1, 0.1, 0.4, 0.19, 0.01],
        [0.1, 0, 0, 0.1, 0.1, 0.69, 0.01],
    ]
)


def _loans(effect: float) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Loans that fail each quarter with a chance that depends on unemployment."""
    random = np.random.default_rng(4)
    quarters = [dt.date(1998 + n // 4, n % 4 * 3 + 1, 1) for n in range(88)]
    level = 6 + 2.5 * np.sin(np.arange(88) / 6)
    rows = []
    for begin in range(60):
        for _ in range(500):
            outcome, end = "open", None
            for now in range(begin, 88):
                if random.random() < 0.02 * np.exp(effect * (level[now] - 6)):
                    outcome, end = "charged_off", quarters[now]
                    break
                if now - begin == 24:
                    outcome, end = "paid", quarters[now]
                    break
            rows.append((quarters[begin], outcome, end))
    loans = pl.DataFrame(
        rows, schema={"start": pl.Date, "outcome": pl.String, "end": pl.Date}, orient="row"
    ).with_columns(
        term=pl.lit(120, pl.Int16),
        approved="start",
        charge_off_month=pl.when(pl.col("outcome") == "charged_off").then("end"),
        paid_month=pl.when(pl.col("outcome") == "paid").then("end"),
    )
    return loans, pl.DataFrame({"month": quarters, "value": level})


@pytest.mark.parametrize("effect", [0.0, 0.2])
def test_the_effect_of_unemployment_is_found(effect: float) -> None:
    loans, unemployment = _loans(effect)
    rows = by_age(lives(loans, LAST), LAST)
    assert unemployment_effect(rows, unemployment).slope == pytest.approx(effect, abs=0.025)


def test_a_payoff_without_a_month_gets_a_life_from_other_loans() -> None:
    start = dt.date(2000, 1, 1)
    loans = pl.DataFrame(
        {
            "start": [start] * 3,
            "approved": [start] * 3,
            "outcome": ["paid", "paid", "never_paid_out"],
            "term": [60, 60, 60],
            "paid_month": [dt.date(2002, 1, 1), None, None],
            "charge_off_month": pl.Series([None] * 3, dtype=pl.Date),
        }
    )
    assert lives(loans, LAST)["months"].to_list() == [24, 24]


def test_the_trees_give_the_wanted_chances() -> None:
    failing = np.full((len(AGES), len(LEFT)), 0.002)
    failing[3, 2] = 0.02
    model = as_trees(MOVES, failing, np.full_like(failing, 0.01))
    trees = Trees.read(model)
    assert model["facts"] == ["status_for_time", "age", "months_left"]

    def chances(age: float, left: float) -> np.ndarray:
        facts = np.array([[status, age, left] for status in range(OPEN)], np.float32)
        raised = np.exp(trees.scores(facts))
        return np.asarray(raised / raised.sum(axis=1, keepdims=True))

    for age, left, wanted in ((AGES[3], LEFT[2], 0.02), (200, 300, 0.002), (AGES[3], 24, 0.002)):
        chance, place = chances(age, left), np.full(OPEN, 1 / OPEN)
        for _ in range(60):
            place = place @ chance[:, :OPEN]
            place /= place.sum()
        assert place @ chance[:, DEFAULT] == pytest.approx(wanted, rel=0.01)
        assert place @ chance[:, PAID_OFF] == pytest.approx(0.01, rel=0.01)
    # Without a start date and months left there is still an answer.
    assert chances(np.nan, np.nan).shape == (OPEN, STATUSES)
    assert np.isfinite(chances(np.nan, np.nan)).all()


def test_scores_that_already_fit_are_left_alone() -> None:
    worse, pays = add_to_scores(MOVES, 0.002, 0.01)
    again = add_to_scores(MOVES, 0.004, 0.01)
    assert again[0] > worse
    assert np.isfinite([worse, pays]).all()
