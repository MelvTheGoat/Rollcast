"""Write the page about the car loan data: how much there is, its faults, and what is left out.

Run: uv run python -m pipeline.data_page --data work/cars
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.results import markdown

PAGE = Path("docs/car-loan-data.md")


def _sum(pools: dict[str, Any], name: str) -> float:
    return sum(float(pool["notes"].get(name) or 0) for pool in pools.values())


def lender_table(pools: dict[str, Any], totals: pl.DataFrame, checks: dict[str, Any]) -> str:
    rows = []
    for lender in sorted({pool["lender"] for pool in pools.values()}):
        mine = {cik: pool for cik, pool in pools.items() if pool["lender"] == lender}
        months = totals.filter((pl.col("lender") == lender) & pl.col("follows"))
        no_charge_off = months.filter(~pl.col("has_charged_off")).height
        no_recovery = months.filter(~pl.col("has_recovered")).height
        rows.append(
            [
                lender,
                str(len(mine)),
                str(sum(bool(checks.get(cik, {}).get("use")) for cik in mine)),
                f"{sum(pool['loans'] for pool in mine.values()):,}",
                min(pool["first_month"] for pool in mine.values()),
                f"{100 * no_charge_off / max(1, months.height):.0f}%",
                f"{100 * no_recovery / max(1, months.height):.0f}%",
            ]
        )
    head = ["Lender", "Pools", "Used", "Loans", "First month"]
    lost = ["Months with no charge-offs given", "Months with no recoveries given"]
    return markdown([*head, *lost], rows)


def left_out(pools: dict[str, Any], checks: dict[str, Any]) -> str:
    rows = [
        [
            pool["name"],
            cik,
            ", ".join(checks[cik]["reasons"]) if cik in checks else "only one month",
        ]
        for cik, pool in sorted(pools.items(), key=lambda item: item[1]["name"])
        if not checks.get(cik, {}).get("use")
    ]
    return markdown(["Pool", "Number at the SEC", "Reason"], rows)


def make_page(pools: dict[str, Any], totals: pl.DataFrame, checks: dict[str, Any]) -> str:
    loans = sum(pool["loans"] for pool in pools.values())
    rows = sum(pool["rows"] for pool in pools.values())
    first = min(pool["first_month"] for pool in pools.values())
    last = max(pool["last_month"] for pool in pools.values())
    missing = sum(len(pool["notes"].get("missing_months") or []) for pool in pools.values())
    strange = sum(len(p["notes"].get("files_of_another_pool") or []) for p in pools.values())
    used = sum(bool(entry["use"]) for entry in checks.values())
    compared = sum(entry["months_compared_with_lender"] for entry in checks.values())
    faults = [
        [
            "Months that were filed again with corrections",
            f"{_sum(pools, 'corrected_months'):,.0f}",
            "The last version is used",
        ],
        [
            "Months that are missing in the public copy",
            f"{missing:,}",
            "The month after it holds two months of losses, so it is left out of all tests",
        ],
        [
            "Charge-offs with no amount",
            f"{_sum(pools, 'worked_out_charge_offs'):,.0f}",
            "The balance that was left is used",
        ],
        [
            "Charge-offs repeated in later months",
            f"USD {abs(_sum(pools, 'repeated_charge_offs')) / 1e6:,.0f} million",
            "Only the first one is counted",
        ],
        [
            "Loans that got a new number",
            f"{_sum(pools, 'new_numbers'):,.0f}",
            "Followed under the old number, if all fixed facts and the balance are the same",
        ],
        [
            "Months whose file holds the loans of another pool",
            f"{strange:,}",
            "Left out, like a missing month",
        ],
        [
            "Loans that leave the file with money still owed",
            f"{_sum(pools, 'gone_loans'):,.0f}",
            "Counted as paid off, or as a default if 90 or more days late when last seen",
        ],
        [
            "Loans listed that were never in the pool",
            f"{_sum(pools, 'never_in_pool'):,.0f}",
            "Left out",
        ],
        [
            "Same loan twice in one month",
            f"{_sum(pools, 'double_rows'):,.0f}",
            "Only one row is kept",
        ],
    ]
    parts = [
        "# Car loan data",
        "This page is written by a script. Do not edit it by hand. The command is at the end. "
        "[Data](data.md) says where the files come from.",
        "## How much there is",
        f"{len(pools)} pools from {len({pool['lender'] for pool in pools.values()})} lenders, "
        f"{loans:,} loans and {rows:,} loan-months, from {first} to {last}.",
        "## Checks",
        "Three checks look inside the files. The balance at the start of a month must be the "
        "balance at the end of the month before. Payments and charge-offs must explain how the "
        "balance changed. And no more than 10% of the loans may be missing from one file to the "
        "next. A month passes if the gap is at most 1% of the balance, and 9 of 10 months must "
        f"pass. {used} of {len(pools)} pools pass and are used.",
        _lender_line(compared),
        "## Pools that are left out",
        left_out(pools, checks),
        "## Faults in the files and what we do",
        markdown(["Fault", "How many", "What we do"], faults),
        "## By lender",
        "Some months have no amount at all for charge-offs or for money that came back. Either "
        "there was none, or the public copy lost the column. We cannot tell, so we treat it as not "
        "known, never as zero. Lenders also differ in when they count a loan as lost and how fast "
        "they sell the car, so do not compare their losses without care.",
        lender_table(pools, totals, checks),
        "## How to repeat this",
        "The workflow [`load-cars.yml`](../.github/workflows/load-cars.yml) loads the data. Then:",
        "```bash\nuv run python -m pipeline.data_page --data work/cars\n```",
    ]
    return "\n\n".join(parts) + "\n"


def _lender_line(compared: int) -> str:
    if compared:
        return f"We also compared {compared:,} months with the lenders' own monthly reports."
    return (
        "Another check, against the lenders' own monthly reports for every pool, has not run "
        "yet. It needs a contact email for the SEC. Two pools were compared by hand, and "
        "[both matched](decisions/0011-car-loans-from-a-public-copy.md)."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    options = parser.parse_args()
    pools = json.loads((options.data / "pools.json").read_text())
    checks = json.loads((options.data / "checks.json").read_text())
    totals = pl.read_parquet(options.data / "totals.parquet")
    PAGE.write_text(make_page(pools, totals, checks), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
