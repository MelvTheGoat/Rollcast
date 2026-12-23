"""Load US small business loans (SBA 7(a) and 504) with their final outcome.

The files hold names and addresses of the businesses. Those columns are never read.
"""

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import polars as pl

from pipeline.web import Web

SITE = "https://data.sba.gov"
PAGE = f"{SITE}/dataset/7a-504-foia"
FILES = re.compile(r'href="([^"]+/FOIA_(?:504|7a)_[^"/]+_asof_(\d{6})\.csv)"', re.IGNORECASE)
EXPECTED_FILES = 6

# The only columns that are read.
WANTED = (
    "Program", "GrossApproval", "SBAGuaranteedApproval", "ApprovalDate", "FirstDisbursementDate",
    "InitialInterestRate", "FixedorVariableInterestInd", "TermInMonths", "NaicsCode",
    "ProjectState", "BusinessAge", "LoanStatus", "PaidInFullDate", "ChargeOffDate",
    "GrossChargeOffAmount", "RevolverStatus",
)  # fmt: skip
OUTCOMES = {
    "PIF": "paid",
    "CLOSED": "paid",
    "CHGOFF": "charged_off",
    "EXEMPT": "open",
    "CANCLD": "never_paid_out",
    "COMMIT": "never_paid_out",
    "NOTFUNDED": "never_paid_out",
}
# Loans paid off earlier were all given one of these dates, so their real date is not known.
FILLED_DATES = 0.25  # one month holds more than this share of the payoffs of an approval year


def find_files(web: Web) -> list[str]:
    """The addresses of the newest files. They carry a date, so they are read from the page."""
    found = {(day, url) for url, day in FILES.findall(web.read(PAGE).decode("utf-8", "replace"))}
    if not found:
        raise ValueError("the SBA page lists no loan files any more")
    newest = max(day for day, _ in found)
    urls = sorted(url for day, url in found if day == newest)
    if len(urls) != EXPECTED_FILES:
        raise ValueError(f"expected {EXPECTED_FILES} SBA files, found {len(urls)}")
    return [url if url.startswith("https://") else SITE + url for url in urls]


def read_file(path: Path) -> pl.DataFrame:
    header = pl.read_csv(path, n_rows=0, infer_schema=False).columns
    raw = pl.read_csv(
        path,
        columns=[name for name in WANTED if name in header],
        infer_schema=False,
        encoding="utf8-lossy",
    )
    return tidy(raw)


def tidy(raw: pl.DataFrame) -> pl.DataFrame:
    raw = raw.with_columns(
        pl.lit(None, pl.String()).alias(name) for name in WANTED if name not in raw.columns
    )

    def number(name: str) -> pl.Expr:
        return pl.col(name).str.strip_chars().cast(pl.Float64, strict=False)

    def month(name: str) -> pl.Expr:
        return pl.col(name).str.to_date("%Y-%m-%d", strict=False).dt.truncate("1mo")

    status = pl.col("LoanStatus").str.replace_all(r"\s", "").str.to_uppercase()
    age = pl.col("BusinessAge").str.to_lowercase()
    amount = number("GrossApproval")
    return raw.select(
        pl.col("Program").str.strip_chars().alias("program"),
        month("ApprovalDate").alias("approved"),
        month("FirstDisbursementDate").alias("start"),
        amount.alias("amount"),
        (number("SBAGuaranteedApproval") / amount).cast(pl.Float32).alias("guaranteed"),
        number("TermInMonths").cast(pl.Int16, strict=False).alias("term"),
        (number("InitialInterestRate") / 100).cast(pl.Float32).alias("rate"),
        (pl.col("FixedorVariableInterestInd") == "F").alias("fixed_rate"),
        pl.col("NaicsCode").str.slice(0, 2).alias("industry"),
        pl.col("ProjectState").alias("state"),
        # The words changed over the years, so only the clear cases are kept.
        pl.when(age.str.contains("startup|new"))
        .then(pl.lit("new"))
        .when(age.str.contains("existing"))
        .then(pl.lit("existing"))
        .alias("business_age"),
        (pl.col("RevolverStatus") == "Y").alias("credit_line"),
        status.replace_strict(OUTCOMES, default=None).alias("outcome"),
        month("PaidInFullDate").alias("paid_month"),
        month("ChargeOffDate").alias("charge_off_month"),
        number("GrossChargeOffAmount").alias("charged_off"),
    )


def mark_filled_dates(loans: pl.DataFrame) -> pl.DataFrame:
    """Empty the payoff months that were filled in later for many loans at once."""
    year = pl.col("approved").dt.year()
    paid = loans.filter(pl.col("paid_month").is_not_null()).with_columns(year=year)
    counts = paid.group_by("program", "year", "paid_month").len()
    counts = counts.with_columns(share=pl.col("len") / pl.col("len").sum().over("program", "year"))
    filled = counts.filter((pl.col("share") > FILLED_DATES) & (pl.col("len") > 100))
    keys = ["program", "year", "paid_month"]
    marked = loans.with_columns(year=year).join(
        filled.select(*keys, pl.lit(True).alias("filled")), on=keys, how="left"
    )
    known = pl.col("filled").is_null()
    return marked.with_columns(
        pl.when(known).then("paid_month").alias("paid_month"),
        (known & pl.col("paid_month").is_not_null()).alias("payoff_month_known"),
    ).drop("year", "filled")


def charge_offs_by_age(loans: pl.DataFrame, last: pl.Expr) -> pl.DataFrame:
    """Charge-offs for each start year and year of age, against all loans that were paid out.

    Payoff months are not known for old loans, so loans still open cannot be counted. All loans
    that started are used instead. A year of age is complete when every loan could reach it.
    """
    started = loans.filter(pl.col("outcome") != "never_paid_out").with_columns(
        start=pl.coalesce("start", "approved")
    )
    started = started.with_columns(year=pl.col("start").dt.year())
    base = started.group_by("program", "year").agg(
        pl.len().alias("loans"), pl.col("amount").sum().alias("amount")
    )
    lost = started.filter(pl.col("outcome") == "charged_off").with_columns(
        age=((pl.col("charge_off_month") - pl.col("start")).dt.total_days() // 365.25).cast(
            pl.Int32
        )
    )
    counts = lost.group_by("program", "year", "age").agg(
        pl.len().alias("charge_offs"), pl.col("charged_off").sum()
    )
    ages = pl.DataFrame({"age": list(range(26))}, schema={"age": pl.Int32()})
    return (
        base.join(ages, how="cross")
        .filter(pl.date(pl.col("year") + pl.col("age") + 2, 1, 1) <= last)
        .join(counts, on=["program", "year", "age"], how="left")
        .with_columns(pl.col("charge_offs", "charged_off").fill_null(0))
        .sort("program", "year", "age")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("work/small-business"))
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    web = Web("rollcast", per_second=2)
    parts = []
    urls = find_files(web)
    for url in urls:
        with tempfile.TemporaryDirectory() as folder:
            parts.append(read_file(web.save(url, Path(folder) / "loans.csv")))
        print(url.rsplit("/", 1)[1], parts[-1].height, "loans", flush=True)
    loans = pl.concat(parts)
    unknown = loans["outcome"].is_null().sum()
    if unknown > loans.height * 0.01:
        raise ValueError(f"{unknown} loans have a status we do not know")
    loans = mark_filled_dates(loans)
    day = re.search(r"asof_(\d\d)(\d\d)(\d\d)", urls[0])
    if day is None:
        raise ValueError("the SBA files carry no date")
    last = pl.date(2000 + int(day[1]), int(day[2]), int(day[3]))
    ages = charge_offs_by_age(loans, last)
    loans.write_parquet(options.out / "loans.parquet", compression="zstd", compression_level=9)
    ages.write_parquet(options.out / "charge_offs_by_age.parquet")
    about = {
        "source": PAGE,
        "as_of": f"20{day[1]}-{day[2]}-{day[3]}",
        "files": [url.rsplit("/", 1)[1] for url in urls],
        "loans": loans.height,
        "outcomes": dict(
            loans["outcome"].fill_null("not known").value_counts().sort("outcome").rows()
        ),
        "payoff_month_not_known": loans.filter(
            (pl.col("outcome") == "paid") & ~pl.col("payoff_month_known")
        ).height,
    }
    (options.out / "about.json").write_text(json.dumps(about, indent=1) + "\n")
    print(json.dumps(about, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
