"""Clean all monthly files of one car loan pool.

The result is one table of fixed facts, one table of months, and one table of totals by month.
Money is in cents. Loans get a plain number, so the lender's own loan IDs are not kept.
"""

import datetime as dt
from dataclasses import dataclass, field

import polars as pl

from pipeline.car_file import FACTS

CENTS = ("opening", "balance", "scheduled", "paid", "principal", "interest", "other", "adjustment",
         "charged_off", "recovered")  # fmt: skip
# Fields that are empty for most loans. If the source lost the whole column, they are not known.
RARE = ("charged_off", "recovered", "extended", "repossessed", "changed")
# Why a loan left the pool.
PAID, DEFAULT, REMOVED, GONE = 1, 2, 3, 4
CHARGE_OFF_CODE = 4
REMOVED_CODES = (2.0, 3.0, 5.0)
GONE_DEFAULT_DAYS = 90


@dataclass(frozen=True)
class Filing:
    """One monthly file: its number at the SEC, the day it was filed if known, and its loans."""

    accession: str
    filed: dt.date | None
    loans: pl.DataFrame

    @property
    def order(self) -> tuple[int, str]:
        """Later filings have a later year and a higher number."""
        year = int(self.accession[10:12])
        return year, self.accession[12:]


@dataclass
class Pool:
    facts: pl.DataFrame
    months: pl.DataFrame
    totals: pl.DataFrame
    moves: pl.DataFrame
    notes: dict[str, int | float | list[str]] = field(default_factory=dict)


def clean_pool(filings: list[Filing]) -> Pool:
    notes: dict[str, int | float | list[str]] = {}
    rows, known = _one_file_a_month(filings, notes)
    rows = _drop_loans_never_in_pool(rows, notes)
    rows = _fix_values(rows, notes)
    rows = _find_ends(rows, notes)
    numbers = rows.select("id").unique().sort("id").with_row_index("loan")
    rows = rows.join(numbers, on="id").sort("loan", "month")
    facts = _facts(rows)
    months = _months(rows, known)
    totals = _totals(rows, known)
    have = sorted(rows["month"].unique())
    every = pl.date_range(have[0], have[-1], "1mo", eager=True)
    notes["missing_months"] = [str(day)[:7] for day in every if day not in have]
    return Pool(facts, months, totals, _moves(months), notes)


def _one_file_a_month(
    filings: list[Filing], notes: dict[str, int | float | list[str]]
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Take the newest file for each month. A later file for the same month corrects the first."""
    ordered = sorted((f for f in filings if f.loans.height), key=lambda f: f.order)
    parts, known = [], []
    for place, filing in enumerate(ordered):
        parts.append(filing.loans.with_columns(filing=pl.lit(place, pl.Int32)))
        for month in filing.loans["month"].unique():
            # A column that is empty for every loan was not in the file, or was lost in the copy.
            has = {f"has_{name}": filing.loans[name].is_not_null().any() for name in RARE}
            known.append(
                {"month": month, "filing": place, "accession": filing.accession}
                | {"filed": filing.filed}
                | has
            )
    rows = pl.concat(parts)
    schema = {
        "month": pl.Date(),
        "filing": pl.Int32(),
        "accession": pl.String(),
        "filed": pl.Date(),
    }
    files = pl.DataFrame(known, schema=schema | {f"has_{name}": pl.Boolean() for name in RARE})
    newest = files.group_by("month").agg(pl.col("filing").max(), files=pl.len()).sort("month")
    notes["corrected_months"] = int((newest["files"] > 1).sum())
    rows = rows.join(newest.select("month", "filing"), on=["month", "filing"], how="semi")
    before = rows.height
    rows = rows.unique(["id", "month"], keep="last", maintain_order=True)
    notes["double_rows"] = before - rows.height
    known_months = newest.join(files, on=["month", "filing"]).drop("filing").sort("month")
    return rows.drop("filing").sort("id", "month"), known_months


def _drop_loans_never_in_pool(
    rows: pl.DataFrame, notes: dict[str, int | float | list[str]]
) -> pl.DataFrame:
    """The first file can hold loans that were offered but not sold to the pool."""
    first = rows["month"].min()
    if rows["month"].n_unique() < 2:
        notes["never_in_pool"] = 0
        return rows
    seen = rows.group_by("id").agg(pl.col("month").max().alias("last"), pl.col("balance").last())
    never = seen.filter((pl.col("last") == first) & (pl.col("balance") > 0))
    notes["never_in_pool"] = never.height
    return rows.join(never, on="id", how="anti")


def _fix_values(rows: pl.DataFrame, notes: dict[str, int | float | list[str]]) -> pl.DataFrame:
    """Give each lender's values the same meaning."""
    percent = {}
    for name in ("rate", "start_rate", "payment_to_income"):
        middle = rows[name].drop_nulls().filter(rows[name].drop_nulls() > 0).median()
        percent[name] = isinstance(middle, float) and middle > (
            1.0 if name != "start_rate" else 0.6
        )
    # Some lenders write money that came back as a negative number.
    flip = float(rows["recovered"].sum()) < 0
    notes["recoveries_were_negative"] = int(flip)
    zero = pl.lit(0.0)
    return rows.with_columns(
        *(pl.col(name) / 100 for name, is_percent in percent.items() if is_percent),
        pl.when(pl.col("score").is_between(250, 900)).then(pl.col("score")).alias("score"),
        pl.col("days_late").fill_null(zero).clip(0, 9999),
        pl.col("opening", "balance", "months_left").clip(0),
        (-pl.col("recovered") if flip else pl.col("recovered")).alias("recovered"),
    )


def _find_ends(rows: pl.DataFrame, notes: dict[str, int | float | list[str]]) -> pl.DataFrame:
    """Find the month and the reason each loan left, and count each charge-off once."""
    last_month = rows["month"].max()
    rows = (
        rows.with_columns(
            balance_before=pl.col("balance").shift(1).over("id"),
        )
        .with_columns(
            start_owed=pl.max_horizontal("opening", "balance_before").fill_null(0),
            code=pl.col("ended"),
        )
        .with_columns(
            closed=(pl.col("balance").fill_null(0) <= 0) & (pl.col("start_owed") > 0),
            is_final=pl.col("month") == pl.col("month").max().over("id"),
        )
    )
    end = rows.filter("closed").group_by("id").agg(pl.col("month").min().alias("end_month"))
    rows = rows.join(end, on="id", how="left").sort("id", "month")
    after = pl.col("month") > pl.col("end_month")
    at_end = pl.col("month") == pl.col("end_month")
    amount = pl.col("charged_off").fill_null(0)
    repeated = after | (amount == amount.shift(1).over("id").fill_null(0))
    lost = float(rows.filter(repeated & (amount != 0))["charged_off"].sum())
    notes["repeated_charge_offs"] = round(lost, 2)
    left = (
        pl.col("start_owed") - pl.col("principal").fill_null(0) - pl.col("adjustment").fill_null(0)
    )
    guess = at_end & (pl.col("code") == CHARGE_OFF_CODE) & (amount == 0) & (left > 0)
    notes["worked_out_charge_offs"] = rows.filter(guess).height
    notes["worked_out_charge_off_amount"] = round(
        float(rows.filter(guess).select(left).sum().item()), 2
    )
    rows = rows.with_columns(
        charged_off=pl.when(guess).then(left).when(repeated).then(0.0).otherwise(amount),
        repeat=repeated & (amount != 0),
    )
    same_recovery = (
        after
        & (pl.col("recovered") == pl.col("recovered").shift(1).over("id"))
        & pl.col("repeat").fill_null(False)
    )
    rows = rows.with_columns(
        recovered=pl.when(same_recovery).then(0.0).otherwise(pl.col("recovered"))
    )
    gone = pl.col("is_final") & (pl.col("month") < last_month) & (pl.col("balance") > 0)
    notes["gone_loans"] = rows.filter(gone).height
    bad_end = (pl.col("code") == CHARGE_OFF_CODE) | (
        pl.col("charged_off") >= pl.col("start_owed") / 2
    )
    reason = (
        pl.when(at_end & bad_end.fill_null(False))
        .then(DEFAULT)
        .when(at_end & pl.col("code").is_in(REMOVED_CODES))
        .then(REMOVED)
        .when(at_end)
        .then(PAID)
        .when(gone)
        .then(GONE)
    )
    return rows.with_columns(left=reason.cast(pl.Int8), after=after.fill_null(False))


def _facts(rows: pl.DataFrame) -> pl.DataFrame:
    names = [ours for ours, _ in FACTS.values()]
    small = {"term": pl.Int16, "score": pl.Int16, "model_year": pl.Int16}
    codes = ("rate_type", "income_check", "new_or_used", "vehicle_type")
    facts = rows.group_by("loan", maintain_order=True).agg(
        pl.col(name).drop_nulls().first().alias(name) for name in names
    )
    return facts.with_columns(
        *(pl.col(name).cast(kind, strict=False) for name, kind in small.items()),
        *(pl.col(name).cast(pl.Int8, strict=False) for name in codes),
        *(pl.col(name).cast(pl.Float32) for name in ("start_rate", "payment_to_income")),
        *((pl.col(name) * 100).round().cast(pl.Int64) for name in ("amount", "vehicle_value")),
    )


def _months(rows: pl.DataFrame, known: pl.DataFrame) -> pl.DataFrame:
    """Rows while the loan is open, the month it ends, and later months with money coming back.

    In a month where a rare column was missing for every loan, its value stays empty: not known.
    """
    useful = ~pl.col("after") | (pl.col("recovered").fill_null(0) != 0)
    flags = known.select("month", *(f"has_{name}" for name in RARE))
    rows = (
        rows.filter(useful)
        .join(flags, on="month")
        .with_columns(
            pl.when(f"has_{name}").then(pl.col(name).fill_null(0)).alias(name)
            for name in ("recovered", "extended")
        )
    )
    months = rows.select(
        "loan",
        "month",
        *((pl.col(name) * 100).round().cast(pl.Int64) for name in CENTS),
        (pl.col("rate") * 1e5).round().cast(pl.Int32).alias("rate"),
        pl.col("days_late").cast(pl.Int16),
        pl.col("months_left").clip(0, 999).cast(pl.Int16),
        pl.col("extended").clip(0, 99).cast(pl.Int8),
        pl.col("repossessed"),
        pl.when("has_changed").then(pl.col("changed").is_not_null()).alias("changed"),
        "left",
    )
    return months.sort("loan", "month")


def _totals(rows: pl.DataFrame, known: pl.DataFrame) -> pl.DataFrame:
    """Totals for each month, to compare with the lender's own report and with the month before."""
    opened = pl.col("balance") > 0
    late = pl.col("days_late")
    groups = {"31_60": (31, 60), "61_90": (61, 90), "91_120": (91, 120), "over_120": (121, 9999)}
    gap = (
        pl.col("opening").fill_null(0)
        - pl.col("principal").fill_null(0)
        - pl.col("adjustment").fill_null(0)
        - pl.col("charged_off").fill_null(0)
        - pl.col("balance").fill_null(0)
    )
    totals = (
        rows.group_by("month")
        .agg(
            opened.sum().alias("open_loans"),
            *(pl.col(name).fill_null(0).sum().round(2) for name in CENTS),
            pl.col("balance_before").sum().round(2),
            *(
                value.filter(opened & (status() == place)).sum().round(2).alias(f"{name}_{place}")
                for name, value in (("loans", pl.lit(1)), ("balance", pl.col("balance")))
                for place in range(5)
            ),
            (pl.col("left") == DEFAULT).sum().alias("defaults"),
            (pl.col("left") == PAID).sum().alias("paid_off"),
            (pl.col("left") == REMOVED).sum().alias("removed"),
            (pl.col("left") == GONE).sum().alias("gone"),
            pl.col("balance").filter(pl.col("left") == GONE).sum().alias("gone_balance"),
            (pl.col("opening").fill_null(0) - pl.col("balance_before"))
            .abs()
            .sum()
            .round(2)
            .alias("jump"),
            gap.filter(pl.col("start_owed") > 0).abs().sum().round(2).alias("gap"),
            *(
                late.filter(opened).is_between(low, high).sum().alias(f"late_{name}")
                for name, (low, high) in groups.items()
            ),
            *(
                pl.col("balance")
                .filter(opened & late.is_between(low, high))
                .sum()
                .round(2)
                .alias(f"late_{name}_balance")
                for name, (low, high) in groups.items()
            ),
        )
        .sort("month")
    )
    # After a missing month, a row holds the losses and payoffs of more than one month.
    before = pl.col("month").shift(1)
    follows = (before == pl.col("month").dt.offset_by("-1mo")).fill_null(False)
    return totals.with_columns(follows=follows).join(known, on="month")


def status() -> pl.Expr:
    """The status of a loan at the end of a month, as its place in the list of the loan file format.

    0 is on time, 1 to 4 are 30, 60, 90 and 120 or more days late, 5 is default and 6 is paid off.
    Default means that the lender charged the loan off. Empty: the loan left for another reason.
    """
    late = pl.col("days_late")
    return (
        pl.when(pl.col("left") == DEFAULT)
        .then(5)
        .when(pl.col("left") == PAID)
        .then(6)
        .when(pl.col("left") == REMOVED)
        .then(None)
        .when(pl.col("balance") > 0)
        .then(pl.min_horizontal(late // 30, 4))
        .cast(pl.Int8)
    )


def _moves(months: pl.DataFrame) -> pl.DataFrame:
    """How many loans moved from each status to each other one, for each month, with their money."""
    rows = months.with_columns(status=status()).with_columns(
        before=pl.col("status").shift(1).over("loan"),
        owed=pl.col("balance").shift(1).over("loan"),
        month_before=pl.col("month").shift(1).over("loan"),
        next_month=pl.col("month").shift(-1).over("loan"),
    )
    last = months["month"].max()
    moved = rows.filter(
        pl.col("before").is_between(0, 4)
        & pl.col("status").is_not_null()
        & (pl.col("month_before") == pl.col("month").dt.offset_by("-1mo"))
    )
    # A loan that is missing the month after was paid off, unless it was already very late.
    gone = rows.filter((pl.col("left") == GONE) & (pl.col("month") < last)).with_columns(
        month=pl.col("month").dt.offset_by("1mo"),
        before=pl.col("status"),
        owed=pl.col("balance"),
        status=pl.when(pl.col("days_late") >= GONE_DEFAULT_DAYS).then(5).otherwise(6).cast(pl.Int8),
        **{name: pl.lit(None, pl.Int64) for name in ("paid", "principal", "interest", "scheduled")},
        charged_off=pl.lit(None, pl.Int64),
    )
    money = ("owed", "scheduled", "paid", "principal", "interest", "charged_off")
    return (
        pl.concat([moved, gone.select(moved.columns)])
        .group_by("month", "before", "status")
        .agg(pl.len().alias("loans"), *(pl.col(name).sum() for name in money))
        .sort("month", "before", "status")
    )
