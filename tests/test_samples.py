import io

import polars as pl
import pytest

from rollcast import spec
from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.reader import read_table
from tools.make_samples import FILES, FOLDER, business_file

PLANTED = {
    "sample-car-loans.csv": {
        "duplicate_same": 1,
        "negative_balance": 1,
        "missing_days_late": 1,
        "missing_rate": 1,
        "score_out_of_range": 1,
        "repeated_charge_off": 16,
        "past_end": 1,
    },
    "sample-business-loans.xlsx": {
        "total_row": 1,
        "missing_payment": 1,
        "start_after_snapshot": 1,
        "past_end": 3,
    },
    "sample-personal-loans.csv": {
        "unreadable_value": 1,
        "missing_payment": 1,
        "missing_end": 3,
        "past_end": 240,
    },
}


@pytest.mark.parametrize("name", FILES)
def test_the_sample_reads_with_no_help(name: str) -> None:
    table = read_table(FOLDER / name)
    guess = guess_mapping(table)
    assert set(guess.mapping.columns.values()) == set(table.headers)
    assert guess.sure == set(guess.mapping.columns)
    assert not guess.date_order_unclear
    checked = check_loans(table, guess.mapping)
    assert {p.check: p.count for p in checked.problems} == PLANTED[name]
    assert checked.can_test_itself
    assert checked.loans is not None
    assert checked.loans["loan_id"].str.starts_with("SAMPLE-").all()
    assert set(checked.loans["status"]) >= {"on_time", "late_1", "default", "paid_off"}
    assert checked.settings["time_step"] == ("week" if "personal" in name else "month")


@pytest.mark.parametrize("name", [n for n in FILES if n.endswith(".csv")])
def test_the_script_makes_the_same_file(name: str) -> None:
    assert FILES[name]() == (FOLDER / name).read_bytes()


def test_the_script_makes_the_same_excel_cells() -> None:
    made, saved = (
        read_table(business_file(), "x.xlsx"),
        read_table(FOLDER / "sample-business-loans.xlsx"),
    )
    assert made.frame.equals(saved.frame)


def test_money_adds_up_in_the_car_sample() -> None:
    """The balance falls by what was paid, less interest, and by what was charged off."""
    frame = pl.read_csv(io.BytesIO((FOLDER / "sample-car-loans.csv").read_bytes()))
    assert frame.height > 10_000
    table = read_table(FOLDER / "sample-car-loans.csv")
    loans = check_loans(table, guess_mapping(table).mapping).loans
    assert loans is not None
    paid = pl.col("amount_paid")
    before = pl.col("balance").shift(1).over("loan_id")
    interest = (before * pl.col("interest_rate") / 12).round(2)
    expected = before + interest - paid
    gap = loans.filter((paid > 0) & before.is_not_null() & (pl.col("balance") > 0)).select(pl.len())
    assert gap.item() > 10_000
    off = loans.with_columns((pl.col("balance") - expected).abs().alias("gap")).filter(
        (paid > 0) & (pl.col("balance") > 0)
    )
    assert float(off["gap"].drop_nulls().quantile(0.99) or 0) < 0.02


def test_every_column_is_used_by_a_sample() -> None:
    used: set[str] = set()
    for name in FILES:
        used |= set(guess_mapping(read_table(FOLDER / name)).mapping.columns)
    assert set(spec.columns()) - used == {"months_left", "weeks_left"}
