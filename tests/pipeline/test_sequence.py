"""The neural network that the model is compared with. It needs the package group "network"."""

import numpy as np
import polars as pl
import pytest

pytest.importorskip("torch")

from pipeline.learn import score, table_of_moves
from pipeline.move_data import LOAN_FACTS, TIME_FACTS
from pipeline.sequence import chances, train


def _rows(count: int, seed: int) -> pl.DataFrame:
    """Loans that were late five months ago become late again. Only the past months show it."""
    random = np.random.default_rng(seed)
    was_late = random.random(count) < 0.5
    past = np.zeros((count, 12), np.int8)
    past[was_late, 5] = 1
    facts = {name: np.full(count, np.nan, np.float32) for name in (*LOAN_FACTS, *TIME_FACTS)}
    return pl.DataFrame(
        {
            "status": np.zeros(count, np.float32),
            "next_status": (was_late & (random.random(count) < 0.9)).astype(np.int8),
            "weight": np.ones(count, np.float32),
            **facts,
            "past_status": pl.Series(past, dtype=pl.Array(pl.Int8, 12)),
            "past_paid": pl.Series(np.full((count, 12), 10, np.int8), dtype=pl.Array(pl.Int8, 12)),
        }
    )


def test_it_learns_from_the_order_of_the_months() -> None:
    learn, later = _rows(20_000, 1), _rows(5_000, 2)
    found = chances(train(learn, rounds=10, at_once=512), later)
    assert found.sum(axis=1) == pytest.approx(np.ones(5_000))
    assert score(found, later) < 0.5 * score(table_of_moves(learn, later), later)
