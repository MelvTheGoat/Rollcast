"""Match the columns of a file to the columns Rollcast needs.

The guess uses the column names and a look at the values. The user can fix it and save it.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from rollcast import spec, values
from rollcast.reader import ROW, Table

DEFAULT_OPTIONS = {
    "date_order": "day_first",
    "decimal_mark": ".",
    "rate_unit": "percent",
    "rate_period": "year",
    "days_late_unit": "days",
    "payment_every": "month",
    "empty_days_late": "on_time",
}
SAMPLE_ROWS = 20_000


class MappingError(ValueError):
    """The mapping file breaks a rule. The message lists each problem."""


@dataclass(frozen=True)
class Mapping:
    """Which file column fills each Rollcast column, and how to read the values."""

    columns: dict[str, str]
    options: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_OPTIONS))

    def save(self, path: Path) -> None:
        """Save the mapping so it can be used again next month."""
        data = {"version": 1, "columns": self.columns, "options": self.options}
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@dataclass(frozen=True)
class Guess:
    """A guessed mapping. "sure" lists the columns whose names matched word for word."""

    mapping: Mapping
    sure: frozenset[str]
    date_order_unclear: bool


def load_mapping(path: Path) -> Mapping:
    """Read a saved mapping and check it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise MappingError(f"{path.name} is not a JSON file: {error}") from error
    if problems := spec.schema_problems("mapping", data):
        raise MappingError("\n".join(problems))
    return Mapping(data["columns"], data["options"])


def simple(name: str) -> str:
    """Write a column name in lower case words: "currentBalance_USD" is "current balance usd"."""
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def name_score(header: str, column: spec.Column) -> int:
    """How well a file column name fits a Rollcast column, from 0 to 100."""
    if header == simple(column.id) or header in column.names:
        return 100
    words = header.split()
    if any(word in column.not_words for word in words):
        return 0
    best = 0
    for name in column.names:
        wanted = name.split()
        # One short word such as "id" is too weak inside a longer name.
        if set(wanted) <= set(words) and (len(wanted) > 1 or len(wanted[0]) > 3):
            best = max(best, 50 + 40 * len(wanted) // len(words))
    return best


def personal_columns(headers: list[str], used: set[str]) -> list[str]:
    """File columns that look like personal data and are not matched to anything."""
    words = spec.load("columns")
    found = []
    for header in headers:
        name = simple(header)
        inside = any(f" {word} " in f" {name} " for word in words["personal_words"])
        if header not in used and (inside or name in words["personal_headers"]):
            found.append(header)
    return found


def guess_mapping(table: Table) -> Guess:
    """Guess the mapping from the names and the values."""
    sample = table.frame.head(SAMPLE_ROWS)
    texts = {
        name: sample.select(values.clean_text(name, sample.schema[name]).alias("t"))["t"]
        .drop_nulls()
        .rename(name)
        for name in table.headers
    }
    decimal_mark = _guess_decimal_mark(list(texts.values()), table.separator)
    scored = []
    for place, header in enumerate(table.headers):
        for order, column in enumerate(spec.columns().values()):
            score = name_score(simple(header), column)
            if not score:
                continue
            if not _values_fit(texts[header], column.kind, decimal_mark):
                # Keep an exact name as a last choice, so the checks can show the bad values.
                score = 1 if score == 100 else 0
            if score:
                scored.append((-score, order, place, header, column.id))
    columns: dict[str, str] = {}
    sure = set()
    for score, _, _, header, column_id in sorted(scored):
        if column_id not in columns and header not in columns.values():
            columns[column_id] = header
            if score == -100:
                sure.add(column_id)
    columns = {name: columns[name] for name in spec.columns() if name in columns}
    dates = [texts[h] for c, h in columns.items() if spec.columns()[c].kind == "date"]
    order_guess = _guess_date_order(dates)
    options = DEFAULT_OPTIONS | {
        "decimal_mark": decimal_mark,
        "date_order": order_guess or "day_first",
    }
    if "interest_rate" in columns:
        header = columns["interest_rate"]
        options |= _guess_rate(simple(header), texts[header], decimal_mark)
    if "days_late" in columns and re.search(
        r"\b(months|payments|instalments|installments)\b", simple(columns["days_late"])
    ):
        options["days_late_unit"] = "payments"
    if "scheduled_payment" in columns:
        name = simple(columns["scheduled_payment"])
        weekly = _snapshots_are_weekly(texts.get(columns.get("snapshot_date", "")), order_guess)
        if "week" in name or (weekly and "month" not in name):
            options["payment_every"] = "week"
    unclear = order_guess is None and any(
        bool(d.str.contains(r"^\d{1,2}[-/. ]\d{1,2}[-/. ]\d{2,4}").any()) for d in dates
    )
    return Guess(Mapping(columns, options), frozenset(sure), unclear)


def _values_fit(texts: pl.Series, kind: str, decimal_mark: str) -> bool:
    """True if most values can be read as the kind of the column. An empty column fits."""
    if kind == "text" or texts.is_empty():
        return True
    cell = pl.col(texts.name)
    if kind == "date":
        read = pl.coalesce(values.date(cell, True), values.date(cell, False))
    elif kind == "days":
        read = values.days_late(cell, decimal_mark)
    else:
        read = values.number(cell, decimal_mark)
    unique = texts.to_frame().unique()
    good = unique.select(read.is_not_null().mean().alias("share"))["share"][0]
    return float(good) >= 0.5


def _guess_decimal_mark(columns: list[pl.Series], separator: str | None) -> str:
    """Count values that can only be read one way, such as "1.234,56" or "12.5"."""
    comma = point = 0
    for texts in columns:
        body = texts.str.replace_all(r"[^\d.,]", "")
        plain = texts.str.contains(r"^[^\d]{0,5}[\d.,\s'\u00a0]+[^\d]{0,4}$")
        comma += int((plain & body.str.contains(r"^[\d.]*,(\d{1,2}|\d{4,})$")).sum())
        dated = body.str.contains(r"^\d{1,4}\.\d{1,2}\.\d{1,4}$")
        point += int((plain & ~dated & body.str.contains(r"^[\d,]*\.(\d{1,2}|\d{4,})$")).sum())
    if comma == point:
        return "," if separator == ";" else "."
    return "," if comma > point else "."


def _guess_date_order(columns: list[pl.Series]) -> str | None:
    """Look for a day above 12. Return nothing if the dates could be read both ways."""
    day_first = month_first = 0
    for texts in columns:
        parts = texts.unique().str.extract_groups(r"^(\d{1,2})[-/. ](\d{1,2})[-/. ]\d{2,4}")
        first = parts.struct[0].cast(pl.Int32)
        second = parts.struct[1].cast(pl.Int32)
        day_first += int((first > 12).sum())
        month_first += int((second > 12).sum())
    if day_first == month_first:
        return None
    return "day_first" if day_first > month_first else "month_first"


def _snapshots_are_weekly(texts: pl.Series | None, date_order: str | None) -> bool:
    if texts is None:
        return False
    cell = values.date(pl.col(texts.name), date_order != "month_first")
    dates = texts.unique().to_frame().select(cell.alias("d"))["d"].drop_nulls().unique().sort()
    gap = dates.diff().drop_nulls().dt.total_days().median()
    return isinstance(gap, int | float) and 5 <= gap <= 10


def _guess_rate(header: str, texts: pl.Series, decimal_mark: str) -> dict[str, str]:
    """A typical rate below 1 with no percent sign must be a fraction."""
    rates = texts.to_frame().select(values.number(pl.col(texts.name), decimal_mark).alias("r"))["r"]
    middle = rates.filter(rates > 0).median()
    marked = bool(texts.str.contains("%", literal=True).any())
    small = isinstance(middle, float) and middle < 1
    found = {"rate_unit": "fraction" if small and not marked else "percent"}
    if re.search(r"\b(month|monthly|pm)\b", header):
        found["rate_period"] = "month"
    elif re.search(r"\b(week|weekly|pw)\b", header):
        found["rate_period"] = "week"
    return found


__all__ = ["ROW", "Guess", "Mapping", "guess_mapping", "load_mapping", "personal_columns"]
