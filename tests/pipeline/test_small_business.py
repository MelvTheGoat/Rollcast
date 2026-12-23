import datetime as dt
from pathlib import Path

import polars as pl
import pytest

from pipeline.small_business import (
    WANTED,
    charge_offs_by_age,
    find_files,
    mark_filled_dates,
    read_file,
)

HEADER = (
    "Program,BorrName,BorrStreet,BorrCity,BorrZip,BankName,GrossApproval,SBAGuaranteedApproval,"
    "ApprovalDate,FirstDisbursementDate,InitialInterestRate,FixedorVariableInterestInd,"
    "TermInMonths,NaicsCode,ProjectState,BusinessAge,LoanStatus,PaidInFullDate,ChargeOffDate,"
    "GrossChargeOffAmount,RevolverStatus"
)
ROWS = [
    " 7A,Shop One,1 Road,Town,11111,Bank,100000.0,75000.0,2007-03-05,2007-04-30,,,84.0,722110,"
    "CA,New Business,CHGOFF,,2009-06-11,40000.5,N",
    '504,"Shop, Two",2 Road,Town,22222,Bank,50000.0,,2007-03-05,,6.5,F,240.0,,TX,Unanswered,'
    "P I F,2015-05-31,,0.0,Y",
    " 7A,Shop Three,3 Road,Town,33333,Bank,20000.0,10000.0,2007-05-01,,,,60.0,111110,NY,,"
    "CANCLD,,,0.0,N",
]


@pytest.fixture
def loans(tmp_path: Path) -> pl.DataFrame:
    path = tmp_path / "loans.csv"
    path.write_text("\n".join([HEADER, *ROWS]) + "\n")
    return read_file(path)


def test_names_and_addresses_are_never_read(loans: pl.DataFrame) -> None:
    assert not [name for name in WANTED if name.startswith(("Borr", "Bank", "CDC", "Third"))]
    text = loans.write_csv()
    for private in ("Shop", "Road", "Town", "Bank", "11111"):
        assert private not in text


def test_the_values_are_read(loans: pl.DataFrame) -> None:
    first, second, third = loans.to_dicts()
    assert first["program"] == "7A"
    assert first["guaranteed"] == 0.75
    assert first["industry"] == "72"
    assert first["business_age"] == "new"
    assert first["outcome"] == "charged_off"
    assert first["charge_off_month"] == dt.date(2009, 6, 1)
    assert second["outcome"] == "paid"
    assert second["credit_line"] is True
    assert second["business_age"] is None
    assert third["outcome"] == "never_paid_out"


def test_payoff_months_that_were_filled_in_are_emptied() -> None:
    real = [dt.date(2006 + k % 10, 1 + k % 12, 1) for k in range(300)]
    loans = pl.DataFrame(
        {
            "program": "7A",
            "approved": dt.date(1995, 1, 1),
            "paid_month": [dt.date(2005, 5, 1)] * 200 + real,
        }
    )
    marked = mark_filled_dates(loans)
    assert marked["payoff_month_known"].sum() == 300
    assert marked.filter(pl.col("paid_month") == dt.date(2005, 5, 1)).is_empty()


def test_charge_offs_are_counted_against_all_loans_that_started(loans: pl.DataFrame) -> None:
    ages = charge_offs_by_age(loans, pl.date(2010, 9, 30))
    seven = ages.filter(pl.col("program") == "7A").select("age", "loans", "charge_offs")
    # The third loan was never paid out. Age 1 is complete at the start of 2010, age 2 is not.
    assert seven.rows() == [(0, 1, 0), (1, 1, 0)]
    later = charge_offs_by_age(loans, pl.date(2012, 9, 30))
    assert later.filter((pl.col("program") == "7A") & (pl.col("age") == 2))["charge_offs"][0] == 1


class FakeWeb:
    def __init__(self, page: str) -> None:
        self.page = page

    def read(self, url: str) -> bytes:
        return self.page.encode()


def test_the_newest_files_are_found_on_the_page() -> None:
    names = [
        f"{part}_asof_{day}"
        for day in ("260630", "260930")
        for part in ("504_A", "504_B", "7a_A", "7a_B", "7a_C", "7a_D")
    ]
    page = "".join(f'<a href="https://data.sba.gov/x/FOIA_{name}.csv">' for name in names)
    files = find_files(FakeWeb(page))  # type: ignore[arg-type]
    assert len(files) == 6
    assert all("260930" in url for url in files)
    with pytest.raises(ValueError, match="no loan files"):
        find_files(FakeWeb("<p>moved</p>"))  # type: ignore[arg-type]
