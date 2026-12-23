from pathlib import Path

import pytest

from rollcast import spec
from rollcast.mapping import (
    MappingError,
    guess_mapping,
    load_mapping,
    name_score,
    personal_columns,
    simple,
)
from rollcast.reader import read_table


def guess_from(text: str) -> dict[str, str]:
    return guess_mapping(read_table(text.encode(), "x.csv")).mapping.columns


@pytest.mark.parametrize(
    ("name", "expected"),
    [("currentBalance_USD", "current balance usd"), (" Loan-ID ", "loan id"), ("DPD", "dpd")],
)
def test_simple(name: str, expected: str) -> None:
    assert simple(name) == expected


def test_every_known_name_points_to_its_own_column() -> None:
    owners: dict[str, str] = {}
    for column in spec.columns().values():
        for name in column.names:
            assert simple(name) == name, "known names must be in simple form"
            assert name not in owners, f"{name} belongs to {owners.get(name)} and {column.id}"
            owners[name] = column.id


@pytest.mark.parametrize(
    ("header", "column"),
    [
        ("original balance", "balance"),
        ("customer id", "loan_id"),
        ("last payment date", "scheduled_payment"),
        ("maximum days late", "days_late"),
    ],
)
def test_misleading_names_do_not_match(header: str, column: str) -> None:
    assert name_score(header, spec.columns()[column]) == 0


def test_original_and_current_balance_are_told_apart() -> None:
    columns = guess_from("Original Balance,Outstanding Balance USD\n100,50\n")
    assert columns == {"balance": "Outstanding Balance USD", "original_amount": "Original Balance"}


def test_values_break_a_tie() -> None:
    columns = guess_from("Interest Rate,APR\nfixed,12.5\nfloating,9.5\n")
    assert columns["interest_rate"] == "APR"


def test_options_are_found_from_the_values() -> None:
    text = "ID;Snapshot;Monthly Rate;Months in arrears\n1;31.01.2024;0,02;1\n2;31.01.2024;0,03;0\n"
    options = guess_mapping(read_table(text.encode(), "x.csv")).mapping.options
    assert options["decimal_mark"] == ","
    assert options["date_order"] == "day_first"
    assert options["rate_unit"] == "fraction"
    assert options["rate_period"] == "month"
    assert options["days_late_unit"] == "payments"


def test_month_first_dates_are_found() -> None:
    guess = guess_mapping(read_table(b"ID,Snapshot\n1,01/31/2024\n", "x.csv"))
    assert guess.mapping.options["date_order"] == "month_first"
    assert not guess.date_order_unclear


def test_personal_columns_are_listed_but_loan_age_is_not() -> None:
    headers = ["Customer Name", "E-mail", "Loan Age", "Age", "Balance"]
    assert personal_columns(headers, {"Balance"}) == ["Customer Name", "E-mail", "Age"]


def test_a_saved_mapping_reads_back_the_same(tmp_path: Path) -> None:
    mapping = guess_mapping(read_table(b"Loan ID,Balance\n1,5\n", "x.csv")).mapping
    mapping.save(tmp_path / "map.json")
    assert load_mapping(tmp_path / "map.json") == mapping


@pytest.mark.parametrize("text", ["{", '{"version": 1, "columns": {"shoe": "x"}, "options": {}}'])
def test_a_bad_mapping_is_refused(tmp_path: Path, text: str) -> None:
    (tmp_path / "map.json").write_text(text, encoding="utf-8")
    with pytest.raises(MappingError):
        load_mapping(tmp_path / "map.json")
