import datetime as dt
import io

import polars as pl
import xlsxwriter

from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.reader import ROW, read_table

HEADERS = ["Loan ID", "Snapshot Date", "Balance", "DPD", "APR", "Instalment", "Maturity Date"]


def test_the_three_file_types_give_the_same_loans() -> None:
    day, end = dt.date(2024, 1, 31), dt.date(2024, 12, 31)
    rows = [[1001, day, 1000.5, 0, 12.5, 100.25, end], [1002, day, 200.0, 45, 9.0, 20.0, end]]
    frame = pl.DataFrame(rows, schema=HEADERS, orient="row")
    parquet, excel = io.BytesIO(), io.BytesIO()
    frame.write_parquet(parquet)
    book = xlsxwriter.Workbook(excel, {"default_date_format": "dd/mm/yyyy"})
    book.add_worksheet("Notes").write(0, 0, "Read me")
    sheet = book.add_worksheet("Loans")
    sheet.write(0, 0, "Loan book")
    for place, row in enumerate([HEADERS, *rows], start=2):
        sheet.write_row(place, 1, row)
    book.close()
    found = []
    for data, name in (
        (frame.write_csv().encode(), "a.csv"),
        (excel.getvalue(), "a.xlsx"),
        (parquet.getvalue(), "a.parquet"),
    ):
        table = read_table(data, name)
        checked = check_loans(table, guess_mapping(table).mapping)
        assert checked.problems == []
        assert checked.loans is not None
        found.append(checked.loans)
    assert found[0]["loan_id"].to_list() == ["1001", "1002"]
    assert found[0].drop(ROW).equals(found[1].drop(ROW))
    assert found[0].drop(ROW).equals(found[2].drop(ROW))
    assert found[1][ROW].to_list() == [4, 5]
