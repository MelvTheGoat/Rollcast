import datetime as dt

import polars as pl

from pipeline.economy import as_known, monthly_rate, scenario, unemployment_versions


def test_only_what_was_known_on_the_day_is_used() -> None:
    sheet = pl.DataFrame(
        {
            "DATE": ["2008:09", "2008:10", "2008:11"],
            "RUC08Q4": [6.1, 6.5, None],
            "RUC09Q1": [6.2, 6.6, 6.8],
        }
    )
    versions = unemployment_versions(sheet)
    before = as_known(versions, "unemployment", dt.date(2008, 11, 14))
    first = as_known(versions, "unemployment", dt.date(2008, 12, 31))
    corrected = as_known(versions, "unemployment", dt.date(2009, 2, 15))
    assert before.is_empty()
    assert first["value"].to_list() == [6.1, 6.5]
    assert corrected["value"].to_list() == [6.2, 6.6, 6.8]


def test_the_rate_of_a_month_is_known_when_the_month_is_over() -> None:
    text = '"Series Description","x"\n"Time Period","y"\n2020-01-02,1.0\n2020-01-31,2.0\n'
    text += "2020-02-03,ND\n2020-02-04,3.0\n"
    rate = monthly_rate(text)
    assert rate.rows() == [("ten_year_rate", dt.date(2020, 1, 1), dt.date(2020, 2, 1), 1.5)]


def test_a_path_of_the_federal_reserve_is_read() -> None:
    text = "Scenario Name,Date,Unemployment rate,10-year Treasury yield\nSevere,2026 Q2,7.1,2.9\n"
    assert scenario(text, "severe").rows() == [("severe", dt.date(2026, 4, 1), 7.1, 2.9)]
