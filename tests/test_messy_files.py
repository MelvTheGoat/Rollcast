"""Five messy loan files, each untidy in its own way. The file that makes them says how."""

from pathlib import Path

import pytest

from rollcast.mapping import full_name, name_score, simple
from rollcast.spec import columns, load
from rollcast.work import open_file

FILES = Path("web/tests/files")
OPTIONS = {
    "messy-german.csv": {"decimal_mark": ",", "date_order": "day_first", "rate_unit": "percent"},
    "messy-bank-export.csv": {"date_order": "month_first", "rate_unit": "percent"},
    "messy-workbook.xlsx": {"rate_unit": "fraction"},
    "messy-broken.csv": {"rate_unit": "percent"},
    "messy-words-only.txt": {"rate_unit": "fraction"},
}


@pytest.mark.parametrize("name", OPTIONS)
def test_every_needed_column_is_found_by_its_name(name: str) -> None:
    opened = open_file(FILES / name)
    needed = {c.id for c in columns().values() if c.need == "needed"} | {"snapshot_date"}
    assert needed <= opened.mapping.columns.keys()
    assert OPTIONS[name].items() <= opened.mapping.options.items()
    assert opened.checked.snapshots == 8
    loans = opened.checked.loans
    assert loans is not None
    now = loans.filter(loans["period"] == 0)
    # Balances of 700 to 20,000 and rates of 6% to 24%, however the file writes them.
    assert now["balance"].max() < 20_000  # type: ignore[operator]
    assert now["interest_rate"].is_between(0.05, 0.25).all()
    assert set(loans["status"]) > {"on_time", "late_1", "late_2"}


def test_words_alone_tell_how_late_a_loan_is() -> None:
    opened = open_file(FILES / "messy-words-only.txt")
    matched = opened.mapping.columns
    assert matched["days_late"] == matched["lender_status"] == "Loan Status"
    # "Charged Off" has no days in it. That is nothing odd in this column.
    assert {p.check for p in opened.checked.problems} == {"gone_as_paid"}
    loans = opened.checked.loans
    assert loans is not None
    assert (loans["status"] == "default").sum() == 4


def test_names_and_phones_are_left_out() -> None:
    notes = [
        p.check
        for p in open_file(FILES / "messy-broken.csv").checked.problems
        if "person" in p.check
    ]
    assert len(notes) == 2


@pytest.mark.parametrize(
    ("header", "words"),
    [
        ("Mos. Left", "months left"),
        ("Orig. Amt", "original amount"),
        ("P&I Pmt", "p i payment"),
        ("Tage überfällig", "tage uberfallig"),
        ("Numéro du prêt", "numero du pret"),
        ("Straße", "strasse"),
    ],
)
def test_short_forms_and_accents(header: str, words: str) -> None:
    assert full_name(header) == words


def test_every_known_name_is_written_in_full() -> None:
    """If not, it could never match, because the name in the file is written out first."""
    for column in columns().values():
        for name in (*column.names, *column.not_words):
            assert full_name(name) == name, column.id
    personal = load("columns")
    for name in (*personal["personal_words"], *personal["personal_headers"]):
        assert simple(name) == name


@pytest.mark.parametrize(
    ("header", "column"),
    [
        ("Payment Date", "scheduled_payment"),
        ("Payment Method", "scheduled_payment"),
        ("Past Due Payment", "scheduled_payment"),
        ("Tasa de mora", "interest_rate"),
        ("Saldo inicial", "balance"),
    ],
)
def test_names_that_mean_something_else(header: str, column: str) -> None:
    assert name_score(full_name(header), columns()[column]) == 0
