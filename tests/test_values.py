import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from rollcast import values

CASES = json.loads(Path("tests/cases/values.json").read_text(encoding="utf-8"))


def read(text: str, reader: Callable[[pl.Expr], pl.Expr]) -> Any:
    cell = values.clean_text("cell", pl.String())
    return pl.DataFrame({"cell": [text]}).select(reader(cell).alias("value")).item()


@pytest.mark.parametrize(
    ("mark", "text", "expected"),
    [(g["decimal_mark"], *c) for g in CASES["number"] for c in g["cases"]],
)
def test_number(mark: str, text: str, expected: float | None) -> None:
    assert read(text, lambda cell: values.number(cell, mark)) == expected


@pytest.mark.parametrize(
    ("order", "text", "expected"),
    [(g["date_order"], *c) for g in CASES["date"] for c in g["cases"]],
)
def test_date(order: str, text: str, expected: str | None) -> None:
    found = read(text, lambda cell: values.date(cell, order == "day_first"))
    assert (found.isoformat() if found else None) == expected


@pytest.mark.parametrize(
    ("mark", "text", "expected"),
    [(g["decimal_mark"], *c) for g in CASES["days_late"] for c in g["cases"]],
)
def test_days_late(mark: str, text: str, expected: float | None) -> None:
    assert read(text, lambda cell: values.days_late(cell, mark)) == expected


def test_whole_numbers_stored_as_decimals_lose_the_point() -> None:
    frame = pl.DataFrame({"id": [1001.0, 12.5, None]})
    texts = frame.select(values.clean_text("id", pl.Float64()).alias("id"))["id"].to_list()
    assert texts == ["1001", "12.5", None]
