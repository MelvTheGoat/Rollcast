"""Check a loan file and turn it into a clean book of loans.

Every change is counted and listed with its row numbers. Nothing is changed in silence.
"""

import datetime as dt
from dataclasses import dataclass, field, replace
from typing import Any

import polars as pl

from rollcast import spec, values
from rollcast.built_in import BuiltIn
from rollcast.mapping import Mapping, personal_columns, simple
from rollcast.reader import ROW, Table
from rollcast.settings import Settings, default_settings

DAYS_IN_YEAR = 365.25
STEPS_IN_YEAR = {"month": 12.0, "week": DAYS_IN_YEAR / 7}
PAYMENTS_IN_YEAR = {
    "week": DAYS_IN_YEAR / 7,
    "two_weeks": DAYS_IN_YEAR / 14,
    "month": 12.0,
    "quarter": 4.0,
}
PAYMENT_DAYS = {"week": 7, "two_weeks": 14, "month": 30, "quarter": 90}
END_COLUMNS = ("end_date", "months_left", "weeks_left")
ROWS_SHOWN = 100
CLOSED = pl.col("mark").is_in(["default", "paid_off"]).fill_null(False)
KINDS: dict[str, pl.DataType] = {"text": pl.String(), "date": pl.Date()}


@dataclass(frozen=True)
class Problem:
    """What one check found."""

    check: str
    count: int
    column: str | None = None
    rows: list[int] = field(default_factory=list)
    balance: float = 0.0
    detail: str | None = None

    @property
    def level(self) -> str:
        return spec.checks()[self.check].level

    def as_dict(self) -> dict[str, Any]:
        """The problem in the shape of the result format."""
        return {
            "check": self.check,
            "level": self.level,
            "column": self.column,
            "count": self.count,
            "rows": self.rows[:ROWS_SHOWN],
            "balance": self.balance,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class CheckedLoans:
    """The outcome of the checks. "loans" is empty if a problem stopped the work."""

    problems: list[Problem]
    loans: pl.DataFrame | None
    settings: Settings
    report_date: dt.date | None = None
    snapshots: int = 0
    source: tuple[Table, Mapping] | None = field(default=None, repr=False)
    # A model that the user trained. It takes the place of the built-in one.
    own_model: BuiltIn | None = field(default=None, repr=False)

    def as_of(self, date: dt.date) -> "CheckedLoans":
        """Check the same file again with only the rows that were there on an earlier date."""
        if self.source is None:
            raise ValueError("The file is no longer at hand.")
        settings = {**self.settings, "report_date": None}
        found = check_loans(*self.source, settings=settings, report_date=date)
        return replace(found, own_model=self.own_model)

    @property
    def case(self) -> str:
        return "some_history" if self.snapshots >= 3 else "no_history"

    @property
    def can_test_itself(self) -> bool:
        return self.snapshots >= 6


class _StopError(Exception):
    """A problem that makes it impossible to go on."""


def check_loans(
    table: Table,
    mapping: Mapping,
    settings: Settings | None = None,
    report_date: dt.date | None = None,
    date_order_unclear: bool = False,
) -> CheckedLoans:
    """Check every row of a file. Without settings, the time step is found from the dates."""
    work = _Work(table, mapping, settings, report_date)
    if date_order_unclear:
        work.problems.append(Problem("date_order_unclear", 1))
    try:
        work.run()
    except _StopError:
        return CheckedLoans(work.sorted_problems(), None, work.settings or default_settings())
    if work.settings is None or work.report_date is None:
        raise AssertionError("the checks ended without settings or a report date")
    return CheckedLoans(
        work.sorted_problems(),
        work.frame,
        work.settings,
        work.report_date,
        work.snapshots,
        (table, mapping),
    )


class _Work:
    def __init__(
        self,
        table: Table,
        mapping: Mapping,
        settings: Settings | None,
        report_date: dt.date | None,
    ) -> None:
        self.table = table
        self.mapping = mapping
        self.options = mapping.options
        self.settings = settings
        typed = (settings or {}).get("report_date")
        self.report_date = report_date or (dt.date.fromisoformat(typed) if typed else None)
        self.problems: list[Problem] = []
        self.frame = pl.DataFrame()
        self.snapshots = 0

    def run(self) -> None:
        self.read_values()
        self.drop_unusable_rows()
        self.set_time_steps()
        self.fix_amounts()
        self.fix_dates()
        self.fix_terms()
        self.set_status()
        self.look_at_history()
        self.finish()

    # Reporting

    def stop(self, check: str, column: str | None = None, detail: str | None = None) -> None:
        self.problems.append(Problem(check, 1, column=column, detail=detail))

    def report(self, check: str, where: pl.Expr, column: str | None = None) -> None:
        """Note the rows a check found and the money owed in them, each loan counted once."""
        found = self.frame.filter(where.fill_null(False))
        if found.is_empty():
            return
        known = found.filter(pl.col("loan_id").is_not_null()).sort("snapshot_date", ROW)
        latest = known.unique("loan_id", keep="last", maintain_order=True)
        nameless = found.filter(pl.col("loan_id").is_null())
        owed = sum(float(f["balance"].clip(0).sum()) for f in (latest, nameless))
        rows = found[ROW].sort().to_list()
        self.problems.append(Problem(check, len(rows), column, rows, owed))

    def leave_out(self, check: str, where: pl.Expr, column: str | None = None) -> None:
        self.report(check, where, column)
        self.frame = self.frame.filter(~where.fill_null(False))

    def change(self, check: str, column: str, where: pl.Expr, value: pl.Expr) -> None:
        self.report(check, where, column)
        self.frame = self.frame.with_columns(
            pl.when(where.fill_null(False)).then(value).otherwise(pl.col(column)).alias(column)
        )

    def sorted_problems(self) -> list[Problem]:
        order = {name: i for i, name in enumerate(spec.checks())}
        return sorted(self.problems, key=lambda p: (order[p.check], p.column or "", p.detail or ""))

    # Step by step

    def read_values(self) -> None:
        used = self.mapping.columns
        headers = self.table.headers
        for name in personal_columns(headers, set(used.values())):
            self.problems.append(Problem("personal_data", 1, detail=name))
        if self.table.frame.is_empty():
            self.stop("no_rows")
            raise _StopError
        for column_id, header in used.items():
            if header not in headers:
                self.stop("missing_column", column_id, header)
        for column in spec.columns().values():
            if column.need == "needed" and column.id not in used:
                self.stop("missing_column", column.id)
        if not any(name in used for name in END_COLUMNS):
            self.stop("missing_column", "end_date")
        if any(p.check == "missing_column" for p in self.problems):
            raise _StopError

        source = self.table.frame
        texts = source.select(
            ROW, *(values.clean_text(h, source.schema[h]).alias(c) for c, h in used.items())
        ).filter(pl.any_horizontal(pl.col(c).is_not_null() for c in used))
        if texts.is_empty():
            self.stop("no_rows")
            raise _StopError
        mark, day_first = self.options["decimal_mark"], self.options["date_order"] == "day_first"
        reads = []
        for column in spec.columns().values():
            if column.id not in used:
                kind = KINDS.get(column.kind, pl.Float64())
                reads.append(pl.lit(None, dtype=kind).alias(column.id))
                continue
            cell = pl.col(column.id)
            if column.kind == "date":
                cell = values.date(cell, day_first)
            elif column.kind == "days":
                cell = values.days_late(cell, mark)
            elif column.kind != "text":
                cell = values.number(cell, mark)
            reads.append(cell.alias(column.id))
        self.frame = texts.select(ROW, *reads)
        for column_id, header in used.items():
            # In a column that also holds the status, words without days are nothing odd.
            if column_id == "days_late" and header == used.get("lender_status"):
                continue
            if spec.columns()[column_id].kind != "text":
                bad = self.frame[column_id].is_null() & texts[column_id].is_not_null()
                self.report("unreadable_value", pl.lit(bad), column_id)

    def drop_unusable_rows(self) -> None:
        total_words = ("total", "totals", "grand total", "sum", "subtotal", "sub total")
        is_total = pl.col("loan_id").str.to_lowercase().str.strip_chars(" :").is_in(total_words)
        named = float(self.frame.filter(~is_total)["balance"].sum())
        looks_like_sum = (
            pl.col("loan_id").is_null()
            & (pl.col("balance") > 0)
            & ((pl.col("balance") - named).abs() < 0.0001 * max(1.0, abs(named)))
        )
        self.leave_out("total_row", is_total | looks_like_sum)
        self.leave_out("missing_loan_id", pl.col("loan_id").is_null(), "loan_id")
        if "snapshot_date" in self.mapping.columns:
            self.leave_out(
                "missing_snapshot_date", pl.col("snapshot_date").is_null(), "snapshot_date"
            )
        elif self.report_date is None:
            self.stop("no_snapshot_date", "snapshot_date")
            raise _StopError
        else:
            self.frame = self.frame.with_columns(pl.lit(self.report_date).alias("snapshot_date"))
        if self.report_date:
            self.leave_out(
                "after_report_date", pl.col("snapshot_date") > self.report_date, "snapshot_date"
            )
        currencies = self.frame["currency"].str.to_uppercase().drop_nulls().unique().sort()
        if currencies.len() > 1:
            self.stop("mixed_currency", "currency", ", ".join(currencies.head(5)))
            raise _StopError

        self.understand_status()
        closed = pl.col("mark").is_in(["default", "paid_off"]) | (pl.col("charged_off_amount") > 0)
        self.frame = self.frame.with_columns(
            pl.when(closed).then(pl.col("balance").fill_null(0)).otherwise("balance")
        )
        for column_id in ("balance", "interest_rate"):
            if self.frame.height and self.frame[column_id].is_null().all():
                self.stop("empty_column", column_id)
        if self.frame.height and self.options["empty_days_late"] == "leave_out":
            self.leave_out(
                "missing_days_late", pl.col("days_late").is_null() & ~CLOSED, "days_late"
            )
        if any(p.level == "stop" for p in self.problems):
            raise _StopError
        self.leave_out("missing_balance", pl.col("balance").is_null(), "balance")

        same_day = ["loan_id", "snapshot_date"]
        compared = [c for c in self.frame.columns if c not in (ROW, *same_day)]
        self.frame = self.frame.with_columns(
            pl.struct(compared).hash().alias("content")
        ).with_columns(
            pl.int_range(pl.len()).over(same_day).alias("copy"),
            pl.col("content").first().over(same_day).alias("first_content"),
        )
        again = pl.col("copy") > 0
        differs = pl.col("content") != pl.col("first_content")
        self.leave_out("duplicate_different", again & differs, "loan_id")
        self.leave_out("duplicate_same", again, "loan_id")
        self.frame = self.frame.drop("content", "copy", "first_content")
        self.need_rows()

    def need_rows(self) -> None:
        if self.frame.is_empty():
            self.stop("nothing_left")
            raise _StopError

    def understand_status(self) -> None:
        """Turn the lender's own words into default, paid_off, open or nothing."""
        words = spec.load("statuses")["lender_words"]
        known = {word: mark for mark, group in words.items() for word in group}
        meaning: dict[str, str | None] = {}
        for text in self.frame["lender_status"].drop_nulls().unique().to_list():
            name = simple(text)
            mark = known.get(name)
            if mark is None:
                inside = [w for w in known if len(w.split()) > 1 and f" {w} " in f" {name} "]
                mark = known[max(inside, key=len)] if inside else None
            meaning[text] = mark
        self.frame = self.frame.with_columns(
            pl.col("lender_status")
            .replace_strict(meaning, default=None, return_dtype=pl.String)
            .alias("mark")
        )
        self.report(
            "unknown_status",
            pl.col("lender_status").is_not_null() & pl.col("mark").is_null(),
            "lender_status",
        )

    def set_time_steps(self) -> None:
        dates = self.frame["snapshot_date"].unique().sort()
        if self.settings is None:
            gap = dates.diff().drop_nulls().dt.total_days().median()
            weekly = isinstance(gap, int | float) and 5 <= gap <= 10
            self.settings = default_settings("week" if weekly else "month")
        last = dates.to_list()[-1]
        day = pl.col("snapshot_date")
        if self.settings["time_step"] == "month":
            period = (day.dt.year() - last.year) * 12 + (day.dt.month().cast(pl.Int32) - last.month)
        else:
            period = -((pl.lit(last) - day).dt.total_days() / 7).round(0)
        self.frame = self.frame.with_columns(period.cast(pl.Int32).alias("period"))
        same_step = ["loan_id", "period"]
        self.leave_out("extra_snapshot", day < day.max().over(same_step), "snapshot_date")
        self.frame = self.frame.sort("loan_id", "period")
        periods = self.frame["period"].unique().sort().to_list()
        self.snapshots = len(periods)
        holes = periods[-1] - periods[0] + 1 - len(periods)
        if holes:
            self.problems.append(Problem("missing_snapshot", holes, "snapshot_date"))
        self.report_date = self.report_date or last

    def fix_amounts(self) -> None:
        zero = pl.lit(0.0)
        self.change("negative_balance", "balance", pl.col("balance") < 0, zero)
        paid = (pl.col("mark") == "paid_off") & (pl.col("balance") > 0)
        self.change("paid_off_with_balance", "balance", paid, zero)
        owed = pl.col("balance") > 0
        unknown = pl.col("days_late").is_null() & owed & ~CLOSED
        self.change("missing_days_late", "days_late", unknown, zero)
        self.change("negative_days_late", "days_late", pl.col("days_late") < 0, zero)
        days = pl.col("days_late").fill_null(0)
        if self.options["days_late_unit"] == "payments":
            days = days * PAYMENT_DAYS[self.options["payment_every"]]
        score = pl.col("credit_score")
        self.change(
            "score_out_of_range", "credit_score", (score <= 0) | (score > 1000), pl.lit(None)
        )
        positive = ("original_amount", "collateral_value")
        self.frame = self.frame.with_columns(
            days.floor().alias("days_late"),
            *(pl.when(pl.col(c) > 0).then(c).alias(c) for c in positive),
        )
        self.report(
            "balance_above_original",
            pl.col("balance") > 1.5 * pl.col("original_amount"),
            "balance",
        )

    def fix_dates(self) -> None:
        start, end, day = (pl.col(c) for c in ("start_date", "end_date", "snapshot_date"))
        nothing = pl.lit(None, dtype=pl.Date)
        # A snapshot may be dated at the start of the month, so the same month is fine.
        late_start = start.dt.month_start() > day.dt.month_start()
        self.change("start_after_snapshot", "start_date", late_start, nothing)
        self.change("end_before_start", "start_date", end < start, nothing)
        self.report(
            "late_longer_than_age",
            pl.col("days_late") > (day.dt.month_end() - start).dt.total_days(),
            "days_late",
        )

    def fix_terms(self) -> None:
        """Set the rate for a year, the payment for a step and the steps left."""
        if self.settings is None:
            raise AssertionError("the time step is not set")
        step = self.settings["time_step"]
        a_year = STEPS_IN_YEAR[step]
        owed = pl.col("balance") > 0

        scale = 0.01 if self.options["rate_unit"] == "percent" else 1.0
        scale *= STEPS_IN_YEAR.get(self.options["rate_period"], 1.0)
        self.frame = self.frame.with_columns(pl.col("interest_rate") * scale)
        rate = pl.col("interest_rate")
        nothing = pl.lit(None, dtype=pl.Float64)
        self.change("rate_out_of_range", "interest_rate", (rate < 0) | (rate > 10), nothing)
        if self.frame["interest_rate"].is_null().all():
            self.stop("empty_column", "interest_rate")
            raise _StopError
        middle = pl.coalesce(rate.median().over("product_type"), rate.median())
        self.report("missing_rate", rate.is_null() & owed, "interest_rate")
        # A loan's own earlier row is the best source. Later rows would be from the future.
        self.frame = self.frame.with_columns(rate.forward_fill().over("loan_id"))
        self.frame = self.frame.with_columns(rate.fill_null(middle))

        end, day = pl.col("end_date"), pl.col("snapshot_date")
        if step == "month":
            months = (end.dt.year() - day.dt.year()) * 12 + (
                end.dt.month().cast(pl.Int32) - day.dt.month().cast(pl.Int32)
            )
            later_day = (end.dt.day() > day.dt.day()) & (day != day.dt.month_end())
            to_end = (months + later_day.cast(pl.Int32)).cast(pl.Float64)
        else:
            to_end = ((end - day).dt.total_days() / 7).ceil()
        given = pl.coalesce(
            to_end,
            pl.col("months_left") * a_year / 12,
            pl.col("weeks_left") * a_year / STEPS_IN_YEAR["week"],
        )
        payment = pl.col("scheduled_payment")
        per_step = payment * PAYMENTS_IN_YEAR[self.options["payment_every"]] / a_year
        self.frame = self.frame.with_columns(
            given.round(6).ceil().alias("steps_left"),
            pl.when(payment > 0).then(per_step).alias("scheduled_payment"),
        )
        owns_end = pl.col("steps_left").is_not_null()
        end_step = pl.col("steps_left") + pl.col("period")
        self.frame = self.frame.with_columns(
            pl.when(owns_end).then(end_step).forward_fill().over("loan_id").alias("own_end"),
            payment.is_null().alias("no_payment"),
            pl.when(owed & payment.is_null())
            .then(payment.forward_fill().over("loan_id"))
            .otherwise(payment)
            .alias("scheduled_payment"),
        )
        left, each = pl.col("steps_left"), rate / a_year
        interest = pl.col("balance") * each
        by_payment = (
            pl.when(~owed | payment.is_null() | (payment <= interest))
            .then(None)
            .when(each == 0)
            .then(pl.col("balance") / payment)
            .otherwise(-(1 - interest / payment).log() / (1 + each).log())
        )
        self.change(
            "past_end",
            "steps_left",
            (left <= 0) & owed,
            pl.coalesce(by_payment.round(6).ceil(), pl.lit(1.0)),
        )
        no_end = left.is_null() & owed
        self.report("missing_end", no_end, "end_date")
        self.frame = self.frame.with_columns(
            pl.when(no_end)
            .then(
                pl.coalesce(
                    (pl.col("own_end") - pl.col("period")).clip(1), by_payment.round(6).ceil()
                )
            )
            .otherwise(left)
            .alias("steps_left")
        )
        # Closed loans have no time left and must not pull the middle value down.
        self.frame = self.frame.with_columns(
            pl.when(owed).then(left).otherwise(0.0).alias("steps_left")
        )
        self.frame = self.frame.with_columns(left.fill_null(left.filter(owed).median().ceil()))
        if self.frame["steps_left"].is_null().any():
            self.stop("empty_column", "end_date")
            raise _StopError
        self.report("missing_payment", pl.col("no_payment") & owed, "scheduled_payment")
        by_term = (
            pl.when(each == 0)
            .then(pl.col("balance") / left)
            .otherwise(interest / (1 - (1 + each) ** -left))
        )
        self.frame = self.frame.with_columns(
            pl.when(payment.is_null() & owed)
            .then(by_term)
            .otherwise(payment.fill_null(0))
            .alias("scheduled_payment")
        )
        self.report("payment_below_interest", owed & (payment <= interest), "scheduled_payment")

    def set_status(self) -> None:
        """Give each row one status. After a default, a loan stays in default."""
        if self.settings is None:
            raise AssertionError("the settings are not set")
        days, bands = pl.col("days_late"), self.settings["late_bands"]
        failed = (
            (pl.col("mark") == "default")
            | (pl.col("charged_off_amount") > 0)
            | ((days >= self.settings["default_days"]) & (pl.col("balance") > 0))
        ).fill_null(False)
        self.frame = self.frame.with_columns(
            pl.when(failed.cum_max().over("loan_id"))
            .then(pl.lit("default"))
            .when(pl.col("balance") <= 0)
            .then(pl.lit("paid_off"))
            .when(days >= bands[3])
            .then(pl.lit("late_4"))
            .when(days >= bands[2])
            .then(pl.lit("late_3"))
            .when(days >= bands[1])
            .then(pl.lit("late_2"))
            .when(days >= bands[0])
            .then(pl.lit("late_1"))
            .otherwise(pl.lit("on_time"))
            .alias("status")
        )

    def look_at_history(self) -> None:
        """Compare each row with the loan's row before it and after it."""
        if self.settings is None:
            raise AssertionError("the settings are not set")
        lost = pl.col("charged_off_amount")
        repeated = (lost > 0) & (lost == lost.shift(1).over("loan_id"))
        self.change("repeated_charge_off", "charged_off_amount", repeated, pl.lit(0.0))
        before = pl.col("balance").shift(1).over("loan_id")
        self.report("balance_jump", (before > 0) & (pl.col("balance") > 1.1 * before), "balance")

        periods = self.frame["period"].unique().sort()
        following = dict(zip(periods.to_list(), [*periods.to_list()[1:], None], strict=True))
        next_seen = pl.col("period").replace_strict(following, return_dtype=pl.Int32)
        is_last = pl.col("period") == pl.col("period").max().over("loan_id")
        is_open = ~pl.col("status").is_in(["default", "paid_off"])
        gone = is_last & next_seen.is_not_null() & is_open
        very_late = pl.col("days_late") >= self.settings["gone_default_days"]
        self.report("gone_as_default", gone & very_late)
        self.report("gone_as_paid", gone & ~very_late)
        in_next = pl.col("period").shift(-1).over("loan_id") == pl.col("period") + 1
        no_gap = next_seen == pl.col("period") + 1
        self.frame = self.frame.with_columns(
            pl.when(in_next)
            .then(pl.col("status").shift(-1).over("loan_id"))
            .when(gone & no_gap & very_late)
            .then(pl.lit("default"))
            .when(gone & no_gap)
            .then(pl.lit("paid_off"))
            .alias("next_status")
        )

    def finish(self) -> None:
        keep = [
            ROW,
            "loan_id",
            "snapshot_date",
            "period",
            "status",
            "next_status",
            "balance",
            "days_late",
            "interest_rate",
            "scheduled_payment",
            "steps_left",
        ]
        extra = [c.id for c in spec.columns().values() if c.need == "useful"]
        self.frame = self.frame.select(*keep, *extra)
