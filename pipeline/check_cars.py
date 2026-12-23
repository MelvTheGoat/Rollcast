"""Compare our sums with the lender's own monthly reports, and add the filing dates.

It needs the secret SEC_CONTACT_EMAIL. Without it, only the checks inside the files are made:
the balance at the start of a month must be the balance at the end of the month before, and
payments and charge-offs must explain how the balance changed.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.lender_report import compare, matches, read_report
from pipeline.sec import list_forms, report_text, sec_web
from pipeline.web import Web

INSIDE_LIMIT = 0.01  # of the balance at the start of the month
MONTHS_NEEDED = 0.9  # share of months that must pass


def inside_checks(totals: pl.DataFrame) -> pl.DataFrame:
    """For each pool, the share of months whose own numbers add up."""
    months = totals.sort("cik", "month").with_columns(
        first=pl.col("month") == pl.col("month").min().over("cik"),
        follows=pl.col("month").shift(1).over("cik") == pl.col("month").dt.offset_by("-1mo"),
    )
    start = pl.col("opening").clip(1)
    chain = (pl.col("opening") - pl.col("balance_before")).abs() / start <= INSIDE_LIMIT
    explained = pl.col("gap") / start <= INSIDE_LIMIT
    return (
        months.filter(~pl.col("first"))
        .group_by("cik")
        .agg(
            pl.len().alias("months"),
            chain.filter("follows").mean().fill_null(1.0).alias("chain"),
            explained.mean().alias("explained"),
        )
        .sort("cik")
    )


def lender_checks(web: Web, cik: int, totals: pl.DataFrame) -> list[dict[str, Any]]:
    """One row for each month that has a report."""
    rows = {row["month"]: row for row in totals.filter(pl.col("cik") == cik).to_dicts()}
    results = []
    for form in list_forms(web, cik, ("10-D",)):
        html = report_text(web, form)
        report = read_report(html) if html else None
        if report is None or report.month not in rows:
            continue
        differences = compare(rows[report.month], report)
        results.append(
            {
                "cik": cik,
                "month": report.month,
                "matches": matches(differences),
                **{f"{d.name}_theirs": d.theirs for d in differences},
            }
        )
    return results


def verdicts(inside: pl.DataFrame, lender: pl.DataFrame | None) -> dict[str, dict[str, Any]]:
    """Which pools may be used, and why the others are left out."""
    result: dict[str, dict[str, Any]] = {}
    for row in inside.to_dicts():
        reasons = []
        if row["months"] < 3:
            reasons.append("fewer than three months after the first")
        if row["chain"] < MONTHS_NEEDED:
            reasons.append("the balance does not carry over from month to month")
        if row["explained"] < MONTHS_NEEDED:
            reasons.append("payments and charge-offs do not explain the balance")
        compared = 0
        if lender is not None and lender.height:
            mine = lender.filter((pl.col("cik") == row["cik"]) & pl.col("matches").is_not_null())
            compared = mine.height
            if compared and float(mine["matches"].mean() or 0) < MONTHS_NEEDED:  # type: ignore[arg-type]
                reasons.append("the balance is not the one in the lender's own report")
        result[str(row["cik"])] = {
            "use": not reasons,
            "reasons": reasons,
            "months": row["months"],
            "months_compared_with_lender": compared,
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("work/joined"))
    parser.add_argument("--only-inside", action="store_true")
    options = parser.parse_args()
    totals = pl.read_parquet(options.folder / "totals.parquet")
    lender: pl.DataFrame | None = None
    web = None if options.only_inside else sec_web()
    if web:
        rows: list[dict[str, Any]] = []
        for cik in totals["cik"].unique().sort():
            rows += lender_checks(web, cik, totals)
        lender = pl.DataFrame(rows, infer_schema_length=None)
        lender.write_parquet(options.folder / "lender_checks.parquet")
    else:
        print("::notice::No SEC contact email, so the lenders' own reports were not read.")
    result = verdicts(inside_checks(totals), lender)
    (options.folder / "checks.json").write_text(json.dumps(result, indent=1) + "\n")
    print(f"{sum(entry['use'] for entry in result.values())} of {len(result)} pools may be used")
    return 0


if __name__ == "__main__":
    sys.exit(main())
