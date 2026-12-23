"""The parts of the model add up, and moving loans forward keeps every loan and every cent."""

import datetime as dt

import numpy as np
import polars as pl
import pytest

from pipeline.model_forecast import RecoveryCurves, forecast_pool
from pipeline.move_data import Sample, month_table, training_rows
from pipeline.move_model import NAMES, SplitModel, chances, raw_scores, table, train
from pipeline.project import MoneyRates, comes_back, correction, project, thin
from pipeline.ship_model import pack_model
from rollcast.built_in import LOAN_FACTS, TIME_FACTS
from rollcast.trees import Trees

RNG = np.random.default_rng(3)
RATES = np.array(
    [
        [0.93, 0.05, 0.00, 0.00, 0.00, 0.000, 0.020],
        [0.40, 0.35, 0.24, 0.00, 0.00, 0.000, 0.010],
        [0.10, 0.20, 0.30, 0.40, 0.00, 0.000, 0.000],
        [0.05, 0.00, 0.10, 0.25, 0.50, 0.100, 0.000],
        [0.00, 0.00, 0.00, 0.10, 0.50, 0.400, 0.000],
    ]
)


def made_up_months(loans: int = 3000, months: int = 24) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Loans that move by fixed chances, in the form that the loading step saves."""
    first = dt.date(2022, 1, 1)
    random = np.random.default_rng(3)
    days = [dt.date(2022 + k // 12, k % 12 + 1, 1) for k in range(months)]
    rows = []
    for loan in range(loans):
        status, balance = 0, 1_000_000
        for step, day in enumerate(days):
            if step:
                status = int(random.choice(7, p=RATES[status]))
            lost = balance if status == 5 else 0
            paid = balance if status == 6 else (20_000 if status == 0 and step else 0)
            left = 0 if status >= 5 else balance - paid
            rows.append((loan, day, left, paid, lost, status * 30, 60 - step))
            balance = left
            if status >= 5:
                break
    names = ["loan", "month", "balance", "paid", "charged_off", "days_late", "months_left"]
    table_of_months = pl.DataFrame(rows, schema=names, orient="row").with_columns(
        pl.when(pl.col("charged_off") > 0)
        .then(2)
        .when(pl.col("balance") == 0)
        .then(1)
        .cast(pl.Int8)
        .alias("left"),
        rate=pl.lit(10_000),
        extended=pl.lit(0),
        recovered=pl.lit(0),
    )
    facts = pl.DataFrame({"loan": range(loans)}).with_columns(
        start=pl.lit(first),
        score=pl.Series(random.integers(500, 800, loans)),
        amount=pl.lit(1_000_000),
        term=pl.lit(60),
        start_rate=pl.lit(0.1),
        vehicle_value=pl.lit(900_000),
    )
    return facts, table_of_months


@pytest.fixture(scope="module")
def pool() -> pl.DataFrame:
    return month_table(*made_up_months())


@pytest.fixture(scope="module")
def model(pool: pl.DataFrame) -> SplitModel:
    rows = training_rows(pool, 1, Sample(quiet=0.5, paid=1.0, late=1.0))
    return SplitModel(train(rows, rounds=60))


def test_the_two_parts_add_up_to_the_whole_model(pool: pl.DataFrame) -> None:
    rows = training_rows(pool, 2, Sample(0.2, 1.0, 1.0))
    whole = train(rows, rounds=10)
    parts = SplitModel(whole)
    values = table(rows)
    both = parts.loan_scores(values) + parts.time_scores(values)
    np.testing.assert_allclose(both, raw_scores(whole, values), atol=1e-5)  # it adds up in 32 bits
    # Each part ignores the columns of the other one.
    blank = table(rows.with_columns(pl.lit(None).alias(name) for name in TIME_FACTS))
    np.testing.assert_array_equal(parts.loan_scores(blank), parts.loan_scores(values))
    blank = table(rows.with_columns(pl.lit(None).alias(name) for name in LOAN_FACTS))
    np.testing.assert_array_equal(parts.time_scores(blank), parts.time_scores(values))


def test_facts_on_the_forecast_date_use_nothing_later() -> None:
    facts, months = made_up_months(50, 24)
    cut = dt.date(2022, 12, 1)
    known = pl.col("month") <= cut
    whole = month_table(facts, months).filter(known)
    early = month_table(facts, months.filter(known))
    later = ["next_status", "next_paid", "next_charged_off"]
    assert whole.drop(later).equals(early.drop(later))


def test_a_training_row_looks_from_an_earlier_date(pool: pl.DataFrame) -> None:
    rows = training_rows(pool, 5, Sample(1.0, 1.0, 1.0))
    ahead = rows["months_ahead"].to_numpy()
    assert ahead.min() == 0
    assert ahead.max() == 11
    apart = [
        (a.year - b.year) * 12 + a.month - b.month
        for a, b in zip(rows["moved_from"], rows["month"], strict=True)
    ]
    assert apart == ahead.tolist()
    with_age = rows.filter(pl.col("age").is_not_null())
    assert with_age["age"].to_list() == [
        (day.year - 2022) * 12 + day.month - 1 for day in with_age["moved_from"]
    ]
    # Some rows look like they come from a file with fewer facts.
    assert 0.1 < 1 - with_age.height / rows.height < 0.2
    assert 0.15 < (rows["months_known"] == 1).sum() / rows.height < 0.4


def test_loans_and_money_add_up_every_month() -> None:
    count, steps = 40, 30
    loan_part = RNG.normal(size=(count, 5, 7))
    time_part = RNG.normal(size=(2, steps, 5, 7))
    kind = RNG.integers(0, 2, count)
    status = RNG.integers(0, 5, count)
    balance = RNG.uniform(1000, 9000, count)
    zero = np.zeros(count)
    money = MoneyRates(np.zeros((5, 5)), 1.0, 1.0, np.zeros(3))
    add = np.zeros((5, 7))
    done = project(loan_part, time_part, kind, add, status, balance, zero, zero, zero + 1, money)
    # With no payments and no interest, every balance is paid off, lost or still there.
    sums = np.cumsum(done.cash + done.charged_off)
    assert (np.diff(sums) >= 0).all()
    assert sums[-1] <= balance.sum() + 1e-6
    move = chances(loan_part + time_part[kind, 0])
    expected = (move[np.arange(count), status, 5] * balance).sum()
    assert done.charged_off[0] == pytest.approx(expected)
    twice = project(loan_part, time_part, kind, add, status, balance, zero, zero, zero + 2, money)
    np.testing.assert_allclose(twice.defaults, 2 * done.defaults)


def test_one_loan_worked_out_by_hand() -> None:
    # It stays on time with 90%, defaults with 2% and is paid off with 8%.
    with np.errstate(divide="ignore"):
        scores = np.log(np.tile([0.9, 0, 0, 0, 0, 0.02, 0.08], (1, 5, 1)) + 1e-300)
    money = MoneyRates(np.ones((5, 5)), 1.0, 0.5, np.zeros(3))
    done = project(
        scores, np.zeros((1, 2, 5, 7)), np.zeros(1, np.int64), np.zeros((5, 7)),
        np.zeros(1, np.int64), np.array([1000.0]), np.array([110.0]), np.array([0.12]),
        np.ones(1), money,
    )  # fmt: skip
    # Month 1: 0.9 x 110 paid, 0.08 x 1,000 paid off, 0.02 x 1,000 x half lost.
    assert done.cash[0] == pytest.approx(99 + 80)
    assert done.charged_off[0] == pytest.approx(10)
    # Interest is 1% of 1,000, so 100 of each 110 pays the loan down and 900 is left.
    assert done.cash[1] == pytest.approx(0.81 * 110 + 0.9 * 0.08 * 900)
    assert done.charged_off[1] == pytest.approx(0.9 * 0.02 * 900 * 0.5)
    assert done.defaults.tolist() == pytest.approx([0.02, 0.018])


def test_the_correction_finds_the_real_moves() -> None:
    before = RNG.integers(0, 5, 60_000)
    cumulative = RATES.cumsum(axis=1)
    after = (RNG.random(60_000)[:, None] > cumulative[before]).sum(axis=1)
    add = correction(np.zeros((60_000, 7)), before, after, np.ones(60_000))
    np.testing.assert_allclose(chances(add), RATES, atol=0.012)
    # With very few loans the model stays as it was.
    few = correction(np.zeros((2, 7)), before[:2], after[:2], np.ones(2))
    assert np.abs(chances(few) - 1 / 7).max() < 0.05


def test_money_comes_back_after_a_charge_off() -> None:
    back = comes_back(np.array([100.0, 0.0, 50.0]), 2, np.array([0.3, 0.1]))
    assert back.tolist() == pytest.approx([10.0, 15.0])


def test_a_sample_stands_for_all_loans() -> None:
    rows = pl.DataFrame({"status": [0] * 1000 + [2] * 30})
    small = thin(rows, 100, 1)
    assert small.height == 130
    assert small["weight"].sum() == pytest.approx(1030)
    assert thin(rows, 0, 1)["weight"].sum() == 1030


def test_the_forecast_of_a_made_up_pool_is_close(pool: pl.DataFrame, model: SplitModel) -> None:
    newest = 2022 * 12 + 11  # December 2022
    found = forecast_pool(model, pool, newest, 0, 12, np.zeros(12), np.zeros(3))
    assert found is not None
    real = pool.filter(pl.col("month").is_between(dt.date(2022, 12, 1), dt.date(2023, 11, 1)))
    defaults = (real["next_status"] == 5).sum()
    assert found["defaults"].sum() == pytest.approx(defaults, rel=0.15)
    assert found["cash"].sum() == pytest.approx(real["next_paid"].sum(), rel=0.05)
    assert found["net_losses"].sum() == pytest.approx(real["next_charged_off"].sum(), rel=0.15)
    assert RecoveryCurves().of("Nobody").sum() == 0


def test_the_shipped_file_gives_the_same_scores(pool: pl.DataFrame, model: SplitModel) -> None:
    rows = training_rows(pool, 9, Sample(0.2, 1.0, 1.0))
    # Hide a tenth of all cells, so empty facts are tested everywhere.
    values = table(rows)
    values[RNG.random(values.shape) < 0.1] = np.nan
    for name, packed in pack_model(model).items():
        trees = Trees.read(packed)
        columns = [NAMES.index(name) for name in packed["facts"]]
        np.testing.assert_allclose(
            trees.scores(values[:, columns]), getattr(model, f"{name}_scores")(values), atol=2e-5
        )
