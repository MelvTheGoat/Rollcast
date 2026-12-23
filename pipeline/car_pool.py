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
# Facts of a loan that stay the same when the lender gives it a new number.
SAME = ("start", "amount", "term", "start_rate", "score")
MANY_NEW = 0.01  # new numbers, as a share of the loans of a month
OTHER_POOL = 0.5  # share of new loans, and of missing ones, when a file is from another pool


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
    rows, known = _follow_new_numbers(rows, known, notes)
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
    """Take one file for each month.

    Before a pool is final, a lender can file several versions with other loans. We take the one
    with the loans that are there a month later. If they are equal, the newest file is right.
    """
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
    newest = files.group_by("month").agg("filing", files=pl.len()).sort("month")
    notes["corrected_months"] = int((newest["files"] > 1).sum())
    newest = newest.with_columns(pl.Series("filing", _best_files(rows, newest), pl.Int32))
    rows = rows.join(newest.select("month", "filing"), on=["month", "filing"], how="semi")
    before = rows.height
    rows = rows.unique(["id", "month"], keep="last", maintain_order=True)
    notes["double_rows"] = before - rows.height
    known_months = newest.join(files, on=["month", "filing"]).drop("filing").sort("month")
    return rows.drop("filing").sort("id", "month"), known_months


def _best_files(rows: pl.DataFrame, months: pl.DataFrame) -> list[int]:
    """The best file for each month, worked out from the last month back to the first."""
    chosen: list[int] = []
    later: pl.DataFrame | None = None
    for month, files in reversed(months.select("month", "filing").rows()):
        ids = {
            file: rows.filter((pl.col("filing") == file) & (pl.col("month") == month)).select("id")
            for file in files
        }
        best = max(files)
        if len(files) > 1 and later is not None:
            shares = {}
            for file, mine in ids.items():
                both = mine.join(later, on="id", how="semi").height
                shares[file] = both / max(mine.height + later.height - both, 1)
            best = max(files, key=lambda file: (round(shares[file], 3), file))
        chosen.append(best)
        later = ids[best]
    return chosen[::-1]


def _follow_new_numbers(
    rows: pl.DataFrame, known: pl.DataFrame, notes: dict[str, int | float | list[str]]
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Follow loans whose number changed, and leave out a month whose file is from another pool.

    A lender can give every loan a new number. Then the old loans would seem to be paid off. We
    link two numbers only if one ends where the other begins, and all fixed facts are the same,
    and the new opening balance is the old balance.
    """
    parts = {day: rows.filter(pl.col("month") == day) for day in known["month"]}
    days = list(parts)
    linked, wrong = 0, []
    before: pl.DataFrame | None = None
    names: dict[str, str] = {}  # the newest number of a loan and its first number
    for place, day in enumerate(days):
        now = parts[day]
        if names:
            now = now.with_columns(pl.col("id").replace(names))
        if before is not None:
            fresh = now.join(before, on="id", how="anti")
            away = before.filter(pl.col("balance") > 0).join(now, on="id", how="anti")
            if fresh.height > MANY_NEW * now.height and away.height:
                pairs = _link(away, fresh, next_month=before["month"][0] == _month_before(day))
                linked += len(pairs)
                now = now.with_columns(pl.col("id").replace(pairs))
                names = {number: pairs.get(first, first) for number, first in names.items()} | pairs
                if _is_another_pool(
                    before, now, parts[days[place + 1]] if days[place + 1 :] else None
                ):
                    wrong.append(day)
                    continue
        parts[day] = now
        before = now
    notes["new_numbers"] = linked
    notes["files_of_another_pool"] = [str(day)[:7] for day in wrong]
    if not linked and not wrong:
        return rows, known
    rows = pl.concat([part for day, part in parts.items() if day not in wrong])
    return rows.sort("id", "month"), known.filter(~pl.col("month").is_in(wrong))


def _is_another_pool(before: pl.DataFrame, now: pl.DataFrame, after: pl.DataFrame | None) -> bool:
    """Most loans are new here, most old ones are missing, and the new ones do not come again."""
    fresh = now.join(before, on="id", how="anti")
    still_open = before.filter(pl.col("balance") > 0)
    away = still_open.join(now, on="id", how="anti")
    stay = after is not None and fresh.join(after, on="id", how="semi").height > 0
    return (
        fresh.height > OTHER_POOL * now.height
        and away.height > OTHER_POOL * still_open.height
        and not stay
    )


def _month_before(day: dt.date) -> dt.date:
    return (day - dt.timedelta(days=1)).replace(day=1)


def _link(old: pl.DataFrame, new: pl.DataFrame, *, next_month: bool) -> dict[str, str]:
    """New numbers with the old number of the same loan. Loans that look alike are left alone."""
    same = [*SAME, "owed"] if next_month else [*SAME]
    told = ("start", "amount")  # without these, two loans look alike too easily
    old, new = old.drop_nulls(told), new.drop_nulls(told)
    ours = old.select("id", *SAME, owed=pl.col("balance").round(2))
    theirs = new.select("id", *SAME, owed=pl.col("opening").round(2))
    pairs = ours.filter(pl.struct(same).is_unique()).join(
        theirs.filter(pl.struct(same).is_unique()), on=same, nulls_equal=True, suffix="_new"
    )
    return dict(pairs.select("id_new", "id").iter_rows())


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

    def as_share(name: str, highest: float) -> pl.Expr:
        # A lender can change from shares to percents, so each monthly file is judged alone.
        middle = pl.when(pl.col(name) > 0).then(pl.col(name)).median().over("month")
        value = pl.when(middle > highest).then(pl.col(name) / 100).otherwise(pl.col(name))
        return value.alias(name)

    # Some lenders write money that came back as a negative number.
    flip = float(rows["recovered"].sum()) < 0
    notes["recoveries_were_negative"] = int(flip)
    rows = _fill_days_late(rows, notes)
    if _gap(rows.with_columns(adjustment=pl.lit(0.0))) < _gap(rows) * 0.5:
        # Some lenders use this field for something that does not change the balance.
        rows = rows.with_columns(adjustment=pl.lit(None, pl.Float64))
        notes["adjustment_left_out"] = 1
    return rows.with_columns(
        as_share("rate", 1.0),
        as_share("start_rate", 0.6),
        as_share("payment_to_income", 1.0),
        pl.when(pl.col("score").is_between(250, 900)).then(pl.col("score")).alias("score"),
        pl.col("days_late").clip(0, 9999),
        pl.col("opening", "balance", "months_left").clip(0),
        (-pl.col("recovered") if flip else pl.col("recovered")).alias("recovered"),
    )


def _gap(rows: pl.DataFrame) -> float:
    """How much of the change in balance of open loans is not explained."""
    change = pl.col("opening") - pl.col("balance") - pl.col("principal").fill_null(0)
    left = change - pl.col("adjustment").fill_null(0) - pl.col("charged_off").fill_null(0)
    return float(rows.filter(pl.col("balance") > 0).select(left.abs().sum()).item() or 0)


def _fill_days_late(rows: pl.DataFrame, notes: dict[str, int | float | list[str]]) -> pl.DataFrame:
    """Some lenders stop counting days when they take the car back. Those loans are still late."""
    still_open = pl.col("balance") > 0
    empty = pl.col("days_late").is_null() & still_open
    share = float(rows.filter(still_open).select(pl.col("days_late").is_null().mean()).item() or 0)
    rows = rows.sort("id", "month")
    if share > 0.5:  # this lender writes days only for late loans
        return rows.with_columns(pl.col("days_late").fill_null(0))
    known = pl.col("days_late").is_not_null()
    last_days = pl.col("days_late").forward_fill().over("id")
    last_month = pl.when(known).then("month").forward_fill().over("id")
    apart = (pl.col("month") - last_month).dt.total_days()
    taken_back = pl.col("repossessed").fill_null(False)
    worse = pl.when((last_days > 0) | taken_back).then(last_days + apart).otherwise(0)
    # A car that was taken back before our first file: the loan is very late.
    first = pl.when(taken_back).then(90).otherwise(0)
    notes["days_late_worked_out"] = rows.filter(empty).height
    return rows.with_columns(
        days_late=pl.when(empty).then(pl.coalesce(worse, first)).otherwise("days_late").fill_null(0)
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
    # Loans that vanish are counted in the month after, when they are not in the file any more.
    lost = pl.col("days_late") >= GONE_DEFAULT_DAYS
    vanished = (
        rows.filter(pl.col("left") == GONE)
        .group_by(month=pl.col("month").dt.offset_by("1mo"))
        .agg(
            (~lost).sum().alias("gone_paid_loans"),
            pl.col("balance").filter(~lost).sum().round(2).alias("gone_paid"),
            lost.sum().alias("gone_lost_loans"),
            pl.col("balance").filter(lost).sum().round(2).alias("gone_lost"),
        )
    )
    totals = totals.join(vanished, on="month", how="left").with_columns(
        pl.col("gone_paid_loans", "gone_paid", "gone_lost_loans", "gone_lost").fill_null(0)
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
    # Its balance then counts as cash, or as lost.
    gone = rows.filter((pl.col("left") == GONE) & (pl.col("month") < last)).with_columns(
        month=pl.col("month").dt.offset_by("1mo"),
        before=pl.col("status"),
        owed=pl.col("balance"),
        status=pl.when(pl.col("days_late") >= GONE_DEFAULT_DAYS).then(5).otherwise(6).cast(pl.Int8),
        paid=pl.when(pl.col("days_late") < GONE_DEFAULT_DAYS).then("balance"),
        principal=pl.when(pl.col("days_late") < GONE_DEFAULT_DAYS).then("balance"),
        charged_off=pl.when(pl.col("days_late") >= GONE_DEFAULT_DAYS).then("balance"),
        interest=pl.lit(None, pl.Int64),
        scheduled=pl.lit(None, pl.Int64),
    )
    money = ("owed", "scheduled", "paid", "principal", "interest", "charged_off")
    return (
        pl.concat([moved, gone.select(moved.columns)])
        .group_by("month", "before", "status")
        .agg(pl.len().alias("loans"), *(pl.col(name).sum() for name in money))
        .sort("month", "before", "status")
    )
