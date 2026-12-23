"""The likely range around a forecast."""

import statistics

import numpy as np
import pytest

from rollcast import spec
from rollcast.moves import DEFAULT, OPEN, PAID_OFF, Moves
from rollcast.project import Book
from rollcast.ranges import Range, normal_limit, past_range, usual_error

CHANCE = np.zeros((OPEN, PAID_OFF + 1))
CHANCE[0, [0, 1, PAID_OFF]] = 0.94, 0.04, 0.02
CHANCE[1, [0, 1, 2]] = 0.5, 0.3, 0.2
CHANCE[2, [0, 2, 3]] = 0.2, 0.4, 0.4
CHANCE[3, [3, 4]] = 0.3, 0.7
CHANCE[4, [4, DEFAULT]] = 0.4, 0.6


def book_of(loans: int, balance: float = 1000.0) -> Book:
    ones = np.ones(loans)
    status = np.arange(loans) % 20 // 15  # one in four is a month late
    return Book(ones * balance, ones * 0.01, ones * 40, ones * 24, status.astype(float))


def moves_of(months: int) -> Moves:
    """Months that are all the same, so only luck and the usual error are left."""
    counts = [CHANCE * 1000] * months
    payments = np.ones((OPEN, OPEN + 1))
    payments[:, DEFAULT] = 0
    return Moves(
        chance=CHANCE,
        payments=payments,
        seen=np.zeros((OPEN, PAID_OFF + 1), np.int64),
        counted=CHANCE,
        own_weight=1.0,
        weights=np.ones(OPEN),
        by_step=counts,
    )


def range_of(book: Book, months: int = 6, share: float = 0.8) -> Range:
    found = past_range(book, moves_of(months), np.array([0.2]), 12, share, 12.0)
    assert found is not None
    return found


VALUES = {"cash": 5000.0, "recoveries": 100.0, "defaults": 500.0, "net_loss": 400.0}


@pytest.mark.parametrize("share", [0.5, 0.8, 0.95, 0.99])
def test_the_limits_are_those_of_a_bell_curve(share: float) -> None:
    exact = statistics.NormalDist().inv_cdf((1 + share) / 2)
    assert normal_limit(share) == pytest.approx(exact, abs=5e-4)


def test_a_small_book_has_a_wider_range_for_its_size() -> None:
    small, large = range_of(book_of(100)), range_of(book_of(10_000))
    much = {name: value * 100 for name, value in VALUES.items()}
    for name in VALUES:
        low, high = small.around(name, 3, VALUES)
        large_low, large_high = large.around(name, 3, much)
        assert high - low > (large_high - large_low) / 100
        assert low <= VALUES[name] <= high


def test_one_large_loan_makes_the_range_wider() -> None:
    book = book_of(100)
    uneven = Book(book.balance.copy(), book.rate, book.payment, book.steps_left, book.status)
    uneven.balance[0] = 50_000.0
    assert range_of(uneven).loan > 10 * range_of(book).loan


def test_a_large_book_keeps_the_usual_error() -> None:
    huge = range_of(book_of(100_000, balance=0.01))
    values = {name: value * 1e6 for name, value in VALUES.items()}
    low, high = huge.around("defaults", 2, values)
    usual = usual_error("defaults", 2, 12.0) * values["defaults"]
    assert high - values["defaults"] == pytest.approx(usual, rel=0.02)
    assert values["defaults"] - low == pytest.approx(usual, rel=0.02)


def test_a_wider_share_gives_a_wider_range() -> None:
    narrow, wide = range_of(book_of(300), share=0.5), range_of(book_of(300), share=0.95)
    for name in VALUES:
        inner, outer = narrow.around(name, 5, VALUES), wide.around(name, 5, VALUES)
        assert outer[0] <= inner[0]
        assert outer[1] > inner[1]


def test_two_moves_are_needed() -> None:
    assert past_range(book_of(50), moves_of(1), np.array([0.2]), 12, 0.8, 12.0) is None
    assert past_range(book_of(50), moves_of(2), np.array([0.2]), 12, 0.8, 12.0) is not None


def test_the_luck_of_single_loans_is_covered() -> None:
    """Defaults of 200 equal loans with a known chance. The range should hold about 80%."""
    random = np.random.default_rng(4)
    share, loans = 0.02, 200
    luck = range_of(book_of(loans)).parts(
        "defaults", 0, VALUES | {"defaults": loans * share * 1000.0}
    )
    results = random.binomial(loans, share, 4000) * 1000.0
    ends = normal_limit(0.8) * luck.luck
    inside = np.abs(results - loans * share * 1000.0) <= ends
    assert 0.7 <= inside.mean() <= 0.9


def test_the_usual_error_grows_for_six_months() -> None:
    first, later = spec.load("engine")["range_usual_error"]["defaults"]
    assert usual_error("defaults", 0, 12.0) == first
    assert first < usual_error("defaults", 3, 12.0) < later
    assert usual_error("defaults", 5, 12.0) == usual_error("defaults", 30, 12.0) == later
    # A week is a shorter step, so it takes more of them.
    assert usual_error("defaults", 5, 52.0) < later
