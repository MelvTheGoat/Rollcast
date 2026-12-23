"""The built-in model: its facts, its mixing with the user's loans and its reasons."""

import datetime as dt
from dataclasses import replace
from typing import Any

import numpy as np
import polars as pl
import pytest

from rollcast.built_in import in_months, in_order, load, loan_facts, own_past
from rollcast.forecast import Learned, learn, moving_under
from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.project import project
from rollcast.provision import expected_loss
from rollcast.reader import Table, read_table
from rollcast.settings import Settings, default_settings, merge_settings

RNG = np.random.default_rng(11)
HEAD = (
    "Loan ID,Snapshot Date,Balance,Days Late,Interest Rate,Scheduled Payment,Months Left,"
    "Start Date,Original Amount,Credit Score,Collateral Value,Amount Paid,Product Type\n"
)


def _loans(text: str, settings: Settings | None = None) -> pl.DataFrame:
    table = read_table((HEAD + text).encode(), "x.csv")
    checked = check_loans(table, guess_mapping(table).mapping, settings)
    assert checked.loans is not None
    return checked.loans


@pytest.fixture(scope="module")
def cars() -> pl.DataFrame:
    with open("web/public/samples/sample-car-loans.csv", "rb") as file:
        table: Table = read_table(file.read(), "car-loans.csv")
    checked = check_loans(table, guess_mapping(table).mapping)
    assert checked.loans is not None
    return checked.loans


@pytest.fixture(scope="module")
def learned(cars: pl.DataFrame) -> Learned:
    return learn(cars, default_settings())


def test_the_facts_of_a_loan_worked_out_by_hand() -> None:
    loans = _loans(
        "A,2024-01-31,9000,0,12,300,40,2023-01-15,12000,640,10000,300,Car\n"
        "A,2024-02-29,9000,35,12,300,39,2023-01-15,12000,640,10000,0,Car\n"
        "A,2024-03-31,8800,10,12,300,38,2023-01-15,12000,640,10000,450,Car\n"
        "B,2024-03-31,500,0,12,100,5,,,,,,Car\n"
    )
    facts = loan_facts(loans)
    row = facts.filter((pl.col("loan_id") == "A") & (pl.col("period") == 0)).row(0, named=True)
    expected = {
        "score": 640,
        "rate": 0.12,
        "age": 14,
        "months_left": 38,
        "term": 52,
        "loan_to_value": 1.2,
        "payment_share": 300 / 12000,
        "balance_share": 8800 / 12000,
        "worst_3": 1,
        "worst_12": 1,
        "late_months_12": 1,
        "paid_share_3": 750 / 900,
        "status_at_date": 0,
        "months_known": 3,
    }
    assert {name: row[name] for name in expected} == pytest.approx(expected)
    other = facts.filter(pl.col("loan_id") == "B").row(0, named=True)
    empty = ["score", "term", "loan_to_value", "payment_share", "balance_share", "paid_share_3"]
    assert [other[name] for name in empty] == [None] * 6
    # Four months later it is July, and the move into August is next.
    later = in_months(facts.filter(pl.col("loan_id") == "A").tail(1), 4).row(0, named=True)
    assert (later["age"], later["months_left"]) == (18, 34)
    assert (later["months_ahead"], later["season"]) == (4, 8)


def test_a_credit_score_on_another_scale_is_not_used() -> None:
    row = "2024-03-31,900,0,12,100,10,2023-01-15,1200,{},,,Car\n"
    facts = loan_facts(_loans(f"A,{row.format(640)}B,{row.format(900)}"))
    assert facts["score"].null_count() == 2


def test_facts_use_nothing_from_later_months(cars: pl.DataFrame) -> None:
    keep = pl.col("period") <= -4
    whole = loan_facts(cars).filter(keep)
    assert whole.equals(loan_facts(cars.filter(keep)))


def test_more_own_loans_mean_more_weight() -> None:
    scores = np.zeros((4000, 7))
    before = np.zeros(4000, np.int64)
    after = np.where(np.arange(4000) % 4 == 0, 6, 0)
    from rollcast.built_in import chances

    paid = []
    for size in (0, 4, 40, 4000):
        add = own_past(scores[:size], before[:size], after[:size], np.ones(size))
        paid.append(chances(add[0])[6])
    # The model says 1 in 7, the loans say 1 in 4. With 40 loans it is halfway.
    assert paid[0] == pytest.approx(1 / 7)
    assert paid == sorted(paid)
    assert paid[2] == pytest.approx((1 / 7 + 1 / 4) / 2, abs=1e-3)
    assert paid[3] == pytest.approx(1 / 4, abs=2e-3)


def test_the_model_fits_the_moves_in_the_file(cars: pl.DataFrame, learned: Learned) -> None:
    assert learned.by_loan is not None
    recent = cars.filter(pl.col("period").is_between(-6, -1) & (pl.col("status") == "on_time"))
    late = (recent["next_status"] == "late_1").sum() / recent["next_status"].count()
    assert learned.moves.chance[0, 1] == pytest.approx(late, rel=0.25)
    assert learned.moves.chance.sum(axis=1) == pytest.approx(np.ones(5))


def test_a_later_loan_is_never_safer_for_the_same_loan() -> None:
    chance = RNG.dirichlet(np.ones(7) * 0.4, (200, 5))
    ordered = in_order(chance)
    assert ordered.sum(axis=-1) == pytest.approx(np.ones((200, 5)))
    worse = np.cumsum(ordered[..., [5, 4, 3, 2, 1, 0]], axis=-1)
    assert (np.diff(worse, axis=1) >= -1e-12).all()


def _under(learned: Learned, points: float) -> tuple[Any, Any, Any]:
    settings = default_settings()
    scenario = {"unemployment_change": points, "recovery_change": 0, "early_payoff_change": 0}
    moving = moving_under(learned, scenario, settings, 40)
    totals = project(learned.book, moving, learned.moves.payments)
    curve = learned.recovery.curve
    early, lifetime = (
        expected_loss(
            learned.book,
            moving,
            learned.moves.payments,
            curve,
            settings,
            np.full(len(learned.book.balance), stage),
        )
        for stage in (1, 2)
    )
    return totals, lifetime, early


def test_a_worse_economy_never_lowers_losses(learned: Learned) -> None:
    calm, mild, bad = (_under(learned, points) for points in (0, 1, 5))
    slack = 1e-6 * learned.book.balance
    for better, worse in ((calm, mild), (mild, bad)):
        assert (np.cumsum(worse[0].defaults) >= np.cumsum(better[0].defaults) - 1e-6).all()
        assert (worse[1] >= better[1] - slack).all()
        assert (worse[2] >= better[2] - slack).all()
    # The step before and the step after always add up.
    owed = np.array([learned.book.balance.sum(), *calm[0].balance])
    paid = np.array(calm[0].principal) + np.array(calm[0].defaults)
    assert owed[1:] == pytest.approx(owed[:-1] - paid)


def test_each_loan_gets_its_own_chances(learned: Learned) -> None:
    assert learned.by_loan is not None
    calm = {"unemployment_change": 0, "recovery_change": 0, "early_payoff_change": 0}
    moving = moving_under(learned, calm, default_settings(), 3)
    all_loans = moving.at(2)
    some = np.array([5, 2, 9])
    assert np.array_equal(moving.at(2, some), all_loans[some])
    assert np.std(all_loans[:, 0, 1]) > 0


def test_reasons_name_the_facts_that_matter() -> None:
    model = load("car_loans")
    good = "{0},2024-{1}-28,8000,0,6,300,30,2023-01-15,10000,780,12000,300,Car\n"
    text = "".join(
        good.format(f"G{n}", month) for n in range(40) for month in ("01", "02", "03", "04")
    )
    bad = "BAD,2024-{0}-28,9900,{1},24,300,50,2023-01-15,10000,480,6000,{2},Car\n"
    text += bad.format("01", 0, 300) + bad.format("02", 0, 300)
    text += bad.format("03", 15, 0) + bad.format("04", 45, 0)
    settings = default_settings()
    found = learn(_loans(text), settings)
    assert found.built_in is model
    from rollcast.forecast import _late_loans

    (late,) = _late_loans(found, settings)
    assert late["reasons"][0] == "It is 45 days late."
    assert len(late["reasons"]) == 3
    known = ("credit score is 480", "interest rate is 24%", "still owes 99%", "it paid 33%",
             "late in", "The loan was 167%")  # fmt: skip
    assert all(any(part in text for part in known) for text in late["reasons"][1:])


def test_no_model_for_weekly_loans_or_typed_moves(learned: Learned, cars: pl.DataFrame) -> None:
    without = learn(cars, merge_settings({"built_in_model": "none"}))
    assert without.by_loan is None
    assert learned.by_loan is not None
    assert replace(learned, by_loan=None).moves is learned.moves
    assert default_settings("week")["built_in_model"] == "none"
    assert dt.date.fromisoformat(f"{load('car_loans').trained_to}-01").year >= 2025
