"""The XML and the Parquet copy of a loan file must give the same table."""

import datetime as dt
import io
from pathlib import Path

import polars as pl
from polars.testing import assert_frame_equal

from pipeline.car_file import FACTS, MONTHLY, read_copy, read_xml, tidy

XML = b"""<?xml version="1.0" encoding="utf-8"?>
<assetData xmlns="http://www.sec.gov/edgar/document/absee/autoloan/assetdata">
  <assets>
    <assetTypeNumber>Lender 1</assetTypeNumber>
    <assetNumber>A1</assetNumber>
    <reportingPeriodEndingDate>07-31-2023</reportingPeriodEndingDate>
    <originationDate>04/2021</originationDate>
    <originalLoanAmount>19524.94</originalLoanAmount>
    <obligorCreditScore>706</obligorCreditScore>
    <coObligorIndicator>true</coObligorIndicator>
    <vehicleManufacturerName>Nissan</vehicleManufacturerName>
    <reportingPeriodActualEndBalanceAmount>14001.60</reportingPeriodActualEndBalanceAmount>
    <currentDelinquencyStatus>0</currentDelinquencyStatus>
  </assets>
  <assets>
    <assetNumber>A2</assetNumber>
    <reportingPeriodEndingDate>07-31-2023</reportingPeriodEndingDate>
    <obligorCreditScore>none</obligorCreditScore>
    <reportingPeriodActualEndBalanceAmount>0</reportingPeriodActualEndBalanceAmount>
    <chargedoffPrincipalAmount>2532.91</chargedoffPrincipalAmount>
    <zeroBalanceCode>4</zeroBalanceCode>
  </assets>
</assetData>"""


def test_the_xml_is_read_loan_by_loan() -> None:
    table = tidy(read_xml(io.BytesIO(XML)))
    assert table.columns == ["id", "month", *(name for name, _ in (FACTS | MONTHLY).values())]
    first, second = table.to_dicts()
    assert first["month"] == dt.date(2023, 7, 1)
    assert first["start"] == dt.date(2021, 4, 1)
    assert first["amount"] == 19524.94
    assert first["score"] == 706
    assert first["second_borrower"] is True
    assert first["make"] == "NISSAN"
    assert first["charged_off"] is None
    assert second["score"] is None
    assert second["charged_off"] == 2532.91
    assert second["ended"] == 4


def test_the_copy_gives_the_same_table(tmp_path: Path) -> None:
    whole = read_xml(io.BytesIO(XML))
    # One kind of copy keeps every value as text, the other has real types.
    texts = whole.select([c for c in whole.columns if whole[c].is_not_null().any()])
    typed = texts.with_columns(
        pl.col("reportingPeriodEndingDate").str.to_datetime("%m-%d-%Y"),
        ("01/" + pl.col("originationDate")).str.to_datetime("%d/%m/%Y"),
        pl.col("originalLoanAmount").cast(pl.Float64),
        pl.col("coObligorIndicator") == "true",
    )
    for name, table in (("texts", texts), ("typed", typed)):
        path = tmp_path / f"{name}.parquet"
        table.write_parquet(path)
        copy = read_copy(path)
        assert copy is not None
        assert_frame_equal(tidy(copy), tidy(whole))


def test_a_page_of_notes_is_not_a_loan_file(tmp_path: Path) -> None:
    path = tmp_path / "notes.parquet"
    pl.DataFrame({"commentNumber": ["1"], "assetNumber": [""]}).write_parquet(path)
    assert read_copy(path) is None
