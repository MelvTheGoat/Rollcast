"""Rules that must hold for any book and any table of moves."""

from typing import Any

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from rollcast.economy import change_early_payoff, get_worse, scenario_moves
from rollcast.moves import OPEN, Numbers, SameForAll, keep_order, planned_payments
from rollcast.project import Book, project
from rollcast.provision import expected_loss
from rollcast.settings import default_settings

SETTINGS = default_settings("month")
PAYMENTS = planned_payments(SETTINGS)
CURVE = np.array([0.0, 0.1, 0.1])
QUICK = settings(max_examples=60, deadline=None)

weight = st.sampled_from([0.0, 0.01, 0.2, 1.0, 5.0, 40.0])
tables = st.lists(st.lists(weight, min_size=7, max_size=7), min_size=OPEN, max_size=OPEN)
loans = st.lists(
    st.tuples(
        st.floats(1, 1e6),
        st.floats(0, 0.05),
        st.floats(0.01, 2),
        st.integers(1, 60),
        st.integers(0, OPEN - 1),
    ),
    min_size=1,
    max_size=6,
)


def _table(weights: list[list[float]]) -> Numbers:
    raw = np.array(weights) + 1e-3
    return keep_order(raw / raw.sum(axis=1, keepdims=True), np.ones(OPEN))


def _book(rows: list[tuple[float, float, float, int, int]]) -> Book:
    balance, rate, share, left, status = np.array(rows, dtype=np.float64).T
    return Book(balance, rate, balance * share, left, status)


def _loss(book: Any, moves: SameForAll, stage: int) -> Any:
    stages = np.full(len(book.balance), stage)
    return expected_loss(book, moves, PAYMENTS, CURVE, SETTINGS, stages)


def _scenario(**changes: float) -> Any:
    return {
        "unemployment_change": 0.0,
        "recovery_change": 0.0,
        "early_payoff_change": 0.0,
        **changes,
    }


@QUICK
@given(tables, st.floats(0, 3), st.floats(-0.9, 2))
def test_chances_always_add_up_to_one(raw: Any, push: float, change: float) -> None:
    chance = _table(raw)
    for made in (chance, get_worse(chance, push), change_early_payoff(chance, change)):
        assert (made >= 0).all()
        assert np.allclose(made.sum(axis=1), 1)


@QUICK
@given(tables, loans)
def test_balances_and_cash_always_add_up(raw: Any, rows: Any) -> None:
    book = _book(rows)
    totals = project(book, SameForAll([_table(raw)] * 24), PAYMENTS)
    before = float(book.balance.sum())
    for t in range(24):
        after = before - totals.principal[t] - totals.defaults[t]
        assert np.isclose(after, totals.balance[t], rtol=1e-9, atol=1e-6 * book.balance.sum())
        assert min(totals.principal[t], totals.interest[t], totals.defaults[t]) >= 0
        before = totals.balance[t]


@QUICK
@given(tables, loans, st.floats(0, 6), st.floats(0, 6))
def test_a_worse_economy_never_lowers_losses(raw: Any, rows: Any, one: float, two: float) -> None:
    book, chance = _book(rows), _table(raw)
    results = []
    for points in sorted((one, two)):
        scenario = _scenario(unemployment_change=points)
        moves = scenario_moves(chance, np.ones(OPEN), scenario, SETTINGS, 30)
        totals = project(book, moves, PAYMENTS)
        early, lifetime = (_loss(book, moves, stage) for stage in (1, 2))
        results.append((np.cumsum(totals.defaults), lifetime, early))
    slack = 1e-6 * float(book.balance.sum())
    for mild, bad in zip(*results, strict=True):
        assert (bad >= mild - slack).all()


@QUICK
@given(tables, loans)
def test_the_first_year_never_costs_more_than_the_whole_life(raw: Any, rows: Any) -> None:
    book = _book(rows)
    early, lifetime = (_loss(book, SameForAll([_table(raw)] * 40), stage) for stage in (1, 2))
    assert (early <= lifetime * (1 + 1e-9) + 1e-9).all()
    assert (lifetime <= book.balance * (1 + 1e-9)).all()


@QUICK
@given(tables)
def test_a_later_loan_is_never_safer(raw: Any) -> None:
    chance = _table(raw)
    worse = np.cumsum(chance[:, [5, 4, 3, 2, 1, 0]], axis=1)
    assert (np.diff(worse, axis=0) >= -1e-12).all()
