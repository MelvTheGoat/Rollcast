"""Load the economy, with the day on which each number was known.

US unemployment comes with every version that was published. Interest rates and used car prices
are not changed after they are published, so they need only the day they came out.
"""

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import fastexcel
import polars as pl

from pipeline.web import Web

UNEMPLOYMENT = (
    "https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/"
    "data-files/xlsx/rucQvMd.xlsx"
)
RATES = (
    "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15"
    "&series=bcb44e57fb57efbe90002369321bfb3f&lastobs=&from=&to=&filetype=csv&label=include"
    "&layout=seriescolumn"
)
SCENARIOS = "https://www.federalreserve.gov/supervisionreg/files/2026_Final_{}_Domestic.csv"
USED_CARS = "CUUR0000SETA02"  # consumer prices for used cars and trucks, not seasonally adjusted
FIRST_YEAR = 1992
SCHEMA = {"series": pl.String(), "month": pl.Date(), "known": pl.Date(), "value": pl.Float64()}


def unemployment_versions(sheet: pl.DataFrame) -> pl.DataFrame:
    """Each column is one version. 26Q4 is what was known in the middle of that quarter."""
    versions = sheet.unpivot(index=sheet.columns[0], variable_name="version", value_name="value")
    year = pl.col("version").str.extract(r"RUC(\d\d)Q").cast(pl.Int32)
    quarter = pl.col("version").str.extract(r"Q(\d)$").cast(pl.Int32)
    whole_year = pl.when(year >= 60).then(year + 1900).otherwise(year + 2000)
    return (
        versions.select(
            pl.lit("unemployment").alias("series"),
            (pl.col(sheet.columns[0]) + ":01").str.to_date("%Y:%m:%d").alias("month"),
            pl.date(whole_year, quarter * 3 - 1, 15).alias("known"),
            pl.col("value").cast(pl.Float64, strict=False),
        )
        .drop_nulls("value")
        .filter(pl.col("month").dt.year() >= FIRST_YEAR)
        .filter(pl.col("known").dt.year() >= FIRST_YEAR)
    )


def monthly_rate(text: str) -> pl.DataFrame:
    """The mean of the daily 10-year rate. It is known when the month is over."""
    rows = [r for r in csv.reader(io.StringIO(text)) if re.fullmatch(r"\d{4}-\d\d-\d\d", r[0])]
    days = pl.DataFrame(rows, schema=["day", "value"], orient="row").with_columns(
        pl.col("day").str.to_date(), pl.col("value").cast(pl.Float64, strict=False)
    )
    months = days.group_by(month=pl.col("day").dt.truncate("1mo")).agg(pl.col("value").mean())
    last = days["day"].max()
    return (
        months.with_columns(
            series=pl.lit("ten_year_rate"), known=pl.col("month").dt.offset_by("1mo")
        )
        .filter(pl.col("month").dt.year() >= FIRST_YEAR)
        .filter(pl.col("month").dt.month_end() <= last)
        .select(list(SCHEMA))
        .sort("month")
    )


def used_car_prices(key: str, last_year: int) -> pl.DataFrame | None:
    """From the BLS service. Without a key it often refuses, and then there are no prices."""
    version = "v2" if key else "v1"
    span = 20 if key else 10
    rows = []
    for first in range(2006, last_year + 1, span):
        ask = {
            "seriesid": [USED_CARS],
            "startyear": str(first),
            "endyear": str(min(first + span - 1, last_year)),
        } | ({"registrationkey": key} if key else {})
        request = urllib.request.Request(
            f"https://api.bls.gov/publicAPI/{version}/timeseries/data/",
            data=json.dumps(ask).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "rollcast"},
        )
        with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
            reply = json.loads(answer.read())
        if reply["status"] != "REQUEST_SUCCEEDED":
            return None
        for item in reply["Results"]["series"][0]["data"]:
            if re.fullmatch(r"M(0[1-9]|1[0-2])", item["period"]) and _is_number(item["value"]):
                month = dt.date(int(item["year"]), int(item["period"][1:]), 1)
                rows.append({"month": month, "value": float(item["value"])})
    # The index comes out near the middle of the next month. The 20th is a safe day.
    return (
        pl.DataFrame(rows, schema={"month": pl.Date(), "value": pl.Float64()})
        .with_columns(
            series=pl.lit("used_cars"),
            known=pl.col("month").dt.offset_by("1mo").dt.offset_by("19d"),
        )
        .select(list(SCHEMA))
        .sort("month")
    )


def _is_number(text: str) -> bool:
    return re.fullmatch(r"\d+(\.\d+)?", text) is not None


def scenario(text: str, name: str) -> pl.DataFrame:
    """One path of the Federal Reserve, for each quarter."""
    rows = [
        {
            "scenario": name,
            "quarter": dt.date(int(row["Date"][:4]), int(row["Date"][-1]) * 3 - 2, 1),
            "unemployment": float(row["Unemployment rate"]),
            "ten_year_rate": float(row["10-year Treasury yield"]),
        }
        for row in csv.DictReader(io.StringIO(text))
    ]
    return pl.DataFrame(rows)


def as_known(economy: pl.DataFrame, series: str, day: dt.date) -> pl.DataFrame:
    """The months of one series as they looked on a day. Later news and corrections are left out."""
    return (
        economy.filter((pl.col("series") == series) & (pl.col("known") <= day))
        .sort("month", "known")
        .group_by("month", maintain_order=True)
        .agg(pl.col("value").last())
        .select("month", "value")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("work/economy"))
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    web = Web("rollcast", per_second=2)
    sheet = fastexcel.read_excel(web.read(UNEMPLOYMENT)).load_sheet(0).to_polars()
    parts = [unemployment_versions(sheet), monthly_rate(web.read(RATES).decode())]
    today = dt.datetime.now(dt.UTC).date()
    try:
        cars = used_car_prices(os.environ.get("BLS_API_KEY", "").strip(), today.year)
    except OSError:
        cars = None
    if cars is None:
        print("::notice::Used car prices were not loaded. Add the secret BLS_API_KEY to get them.")
    else:
        parts.append(cars)
    economy = pl.concat(parts)
    paths = [
        scenario(web.read(SCENARIOS.format(file)).decode("utf-8-sig"), name)
        for name, file in (
            ("past", "Historic"),
            ("base", "Supervisory_Baseline"),
            ("severe", "Supervisory_Severely_Adverse"),
        )
    ]
    economy.write_parquet(options.out / "economy.parquet")
    pl.concat(paths).write_parquet(options.out / "scenarios.parquet")
    print(economy.group_by("series").agg(pl.len(), pl.col("month").max(), pl.col("known").max()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
