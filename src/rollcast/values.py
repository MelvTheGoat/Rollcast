"""Turn the text in a file into numbers, dates and days late.

Each reader returns the value, or nothing when the cell is empty or cannot be read.
"""

import math

import polars as pl

EMPTY = ("", "-", "--", "n/a", "na", "#n/a", "null", "none", "nan", "nil", "?", ".")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
GROUPED = r"^[+-]?(\d{1,3}(,\d{2,3})*,\d{3}|\d+)?(\.\d*)?([eE][+-]?\d+)?$"


def clean_text(name: str, dtype: pl.DataType) -> pl.Expr:
    """The cell as trimmed text. Cells that only say "empty" become empty."""
    text = pl.col(name)
    if dtype.is_float():
        whole = text.is_finite() & (text == text.round(0)) & (text.abs() < 1e15)
        text = (
            pl.when(whole)
            .then(text.cast(pl.Int64, strict=False).cast(pl.String))
            .otherwise(text.cast(pl.String))
        )
    text = text.cast(pl.String).str.replace_all("\u00a0", " ").str.strip_chars()
    return pl.when(text.str.to_lowercase().is_in(EMPTY)).then(None).otherwise(text)


def number(text: pl.Expr, decimal_mark: str = ".") -> pl.Expr:
    """Read a number such as "1,250.50", "(300)", "NGN 5 000" or "12.5%"."""
    minus = text.str.contains(r"^\(.*\)$|-\s*$")
    body = (
        text.str.replace_all(r"[\s'\u2019\u202f()]", "")
        .str.replace(r"-$", "")
        .str.replace(
            r"^([+-]?)(?:[A-Za-z]{0,3}\p{Sc}|(?i:rs|kr|fr)\.|[A-Za-z]{2,3}|R)([+-]?)", "$1$2"
        )
        .str.replace(r"(?:[A-Za-z]{3}|\p{Sc}|%)$", "")
    )
    if decimal_mark == ",":
        body = body.str.replace_all(".", "\u0001", literal=True)
        body = body.str.replace_all(",", ".", literal=True)
        body = body.str.replace_all("\u0001", ",", literal=True)
    good = body.str.contains(GROUPED) & body.str.contains(r"\d")
    value = (
        pl.when(good)
        .then(body.str.replace_all(",", "", literal=True))
        .otherwise(None)
        .cast(pl.Float64, strict=False)
    )
    return pl.when(minus).then(-value.abs()).otherwise(value)


def date(text: pl.Expr, day_first: bool = True) -> pl.Expr:
    """Read a date in one of the common styles. A month with no day means its last day."""
    text = text.str.to_lowercase()
    month_name = "(" + "|".join(MONTHS) + ")[a-z]*"

    def build(pattern: str, year: int, month: int, day: int | None) -> pl.Expr:
        year_text = text.str.extract(pattern, year)
        year_text = (
            pl.when(year_text.str.len_chars() == 2).then("20" + year_text).otherwise(year_text)
        )
        month_text = text.str.extract(pattern, month).replace_strict(
            {m: str(i) for i, m in enumerate(MONTHS, start=1)},
            default=text.str.extract(pattern, month),
        )
        day_text = text.str.extract(pattern, day) if day else pl.lit("1")
        whole = pl.concat_str(
            year_text, month_text.str.zfill(2), day_text.str.zfill(2), separator="-"
        ).str.to_date("%Y-%m-%d", strict=False)
        return whole if day else whole.dt.month_end()

    clock = r"(?:[ t]+\d{1,2}:\d{2}.*)?$"
    first, second = (2, 1) if day_first else (1, 2)
    serial = text.str.extract(r"^(\d{5})(?:\.\d+)?$", 1).cast(pl.Int32, strict=False)
    return pl.coalesce(
        build(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})" + clock, 1, 2, 3),
        build(r"^(\d{4})(\d{2})(\d{2})$", 1, 2, 3),
        build(r"^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})" + clock, 3, first, second),
        build(rf"^(\d{{1,2}})[-/. ]*{month_name}[-/., ]*(\d{{4}}|\d{{2}})" + clock, 3, 2, 1),
        build(rf"^{month_name} +(\d{{1,2}}),? +(\d{{4}})" + clock, 3, 1, 2),
        build(r"^(\d{4})[-/.](\d{1,2})$", 1, 2, None),
        build(r"^(\d{1,2})[-/.](\d{4})$", 2, 1, None),
        build(rf"^{month_name}[-/., ]*(\d{{4}}|\d{{2}})$", 2, 1, None),
        pl.when(serial.is_between(20_000, 80_000)).then(
            pl.lit("1899-12-30").str.to_date() + pl.duration(days=serial)
        ),
    )


def days_late(text: pl.Expr, decimal_mark: str = ".") -> pl.Expr:
    """Read days late from a number or a band. A band such as "31-60" gives its first day."""
    # "Late (31-120 days)" says the same as "31-120 days".
    low = text.str.to_lowercase().str.replace(r"^(late|past due|overdue|delinquent)[\s:(]+", "")
    return pl.coalesce(
        number(low.str.replace(r"\s*(days?|dpd|months?|payments?)$", ""), decimal_mark),
        pl.when(low.str.contains(r"^(current|on time|not late|up to date|performing)$")).then(0.0),
        low.str.extract(r"^(\d+)\s*(?:-|\u2013|to)\s*\d+\b", 1).cast(pl.Float64, strict=False),
        low.str.extract(r"^(\d+)\s*\+", 1).cast(pl.Float64, strict=False),
        low.str.extract(r"^>=\s*(\d+)", 1).cast(pl.Float64, strict=False),
        low.str.extract(r"^>\s*(\d+)", 1).cast(pl.Float64, strict=False) + 1,
        pl.when(low.str.contains(r"^(<|(in )?grace period$)")).then(1.0),
    )


def percent(share: float, places: int = 0) -> str:
    """Write a share as a percent. Halves go up, the same as in the browser."""
    scale = 10**places
    return f"{math.floor(share * 100 * scale + 0.5) / scale:.{places}f}%"


def whole(value: float) -> str:
    """Write a number without decimals. Halves go up, the same as in the browser."""
    return str(math.floor(value + 0.5))
