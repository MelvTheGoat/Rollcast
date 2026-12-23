"""The totals here are from two real reports, read on 23 December 2026.

CarMax Auto Owner Trust 2021-3, August 2025: SEC filing 0001867436-25-000048, Exhibit 99.1.
Exeter Automobile Receivables Trust 2022-3, October 2026: 0000929638-26-004525, Exhibit 99.1.
Our sums are from the loan files of the same months.
"""

import datetime as dt

import pytest

from pipeline.lender_report import Report, compare, matches, read_report


def row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"


CARMAX = "<table>" + "".join(
    [
        row("Collection Period", "08/01/25-08/31/25"),
        row("Distribution Date", "9/15/2025"),
        row(
            "1. Pool Balance on the close of the last day of the preceding Collection Period",
            "$",
            "191,898,867.70",
        ),
        row("2. Collections allocable to Principal", "$", "14,347,514.72"),
        row("4. Defaulted Receivables", "$", "689,158.53"),
        row(
            "5. Pool Balance on the close of the last day of the related Collection Period",
            "$",
            "176,862,194.45",
        ),
        row("(Ln1 - Ln2 - Ln3 - Ln4)"),
        row("a. 31 to 60 days past due", "1,307", "$", "11,794,012.22"),
        row("b. 61 to 90 days past due", "889", "$", "8,605,169.00"),
        row("c. 91 to 120 days past due", "168", "$", "1,553,770.40"),
        row("d. 121 or more days past due", "0", "$", "0.00"),
    ]
)
EXETER = "<div>" + "".join(
    f"<p>{line}</p>"
    for line in [
        "Collection Period Beginning:",
        "10/01/2026",
        "Collection Period Ending:",
        "10/31/2026",
        "{1} Beginning of period Aggregate Principal Balance",
        "$145,077,053.05",
        "{4} Total cash principal amounts",
        "$4,485,515.96",
        "{5} Receivables becoming Liquidated Receivables during period "
        "(including Cram Down Losses)",
        "$3,422,922.01",
        "{9} End of period Aggregate Principal Balance",
        "$137,163,341.68",
        "31-60 days 1,451 $22,066,183.46 16.09%",
        "61-90 days 697 $11,278,472.43 8.22%",
        "91-120 days 298 $4,647,156.17 3.39%",
        "over 120 days 189 $3,327,411.08 2.43%",
    ]
)


def test_a_report_in_a_table_is_read() -> None:
    report = read_report(CARMAX)
    assert report.month == dt.date(2025, 8, 1)
    assert report.values == {
        "opening": 191_898_867.70,
        "balance": 176_862_194.45,
        "charged_off": 689_158.53,
        "late_31_60_balance": 11_794_012.22,
        "late_61_90_balance": 8_605_169.00,
        "late_91_120_balance": 1_553_770.40,
    }


def test_a_report_with_values_on_the_next_line_is_read() -> None:
    report = read_report(EXETER)
    assert report.month == dt.date(2026, 10, 1)
    assert report.values == {
        "opening": 145_077_053.05,
        "balance": 137_163_341.68,
        "charged_off": 3_422_922.01,
        "late_31_60_balance": 22_066_183.46,
        "late_61_90_balance": 11_278_472.43,
        "late_91_120_balance": 4_647_156.17,
    }


def test_our_sums_match_the_two_reports() -> None:
    carmax = {"opening": 191_890_757.24, "balance": 176_855_082.09}
    exeter = {"opening": 145_077_053.05, "balance": 137_163_341.68, "charged_off": 3_422_922.01}
    assert matches(compare(carmax, read_report(CARMAX))) is True
    differences = compare(exeter, read_report(EXETER))
    assert matches(differences) is True
    assert [d.share for d in differences] == [0, 0, 0]


def test_a_pool_that_does_not_match_or_cannot_be_compared_is_told_apart() -> None:
    assert matches(compare({"balance": 150_000_000.0}, read_report(CARMAX))) is False
    assert matches(compare({"balance": 1.0}, Report(None, {}))) is None


@pytest.mark.parametrize("text", ["", "<p>No totals here, 12 pages</p>", "<td>Pool Balance</td>"])
def test_a_page_without_totals_gives_nothing(text: str) -> None:
    assert read_report(text).values == {}
