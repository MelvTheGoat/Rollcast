"""Read a CSV, Excel or Parquet file into one plain table.

The table keeps the row numbers of the file, so problems can point to the right row.
"""

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import fastexcel
import polars as pl

SEPARATORS = (",", ";", "\t", "|")
LOOK_AHEAD = 50
ROW = "__row"


class ReadError(ValueError):
    """The file cannot be read. The message says why in plain words."""


@dataclass(frozen=True)
class Table:
    """The rows of a file. The column "__row" holds the row number in the file."""

    frame: pl.DataFrame
    separator: str | None = None

    @property
    def headers(self) -> list[str]:
        return [name for name in self.frame.columns if name != ROW]


def read_table(source: Path | bytes, name: str | None = None) -> Table:
    """Read a file from disk, or from bytes with a file name that shows its type."""
    data = source if isinstance(source, bytes) else source.read_bytes()
    file_name = name or (source.name if isinstance(source, Path) else "")
    if not data:
        raise ReadError("The file is empty.")
    if data[:4] == b"PAR1":
        return _read_parquet(data)
    if data[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0"):
        return _read_excel(data)
    if file_name.lower().endswith((".xlsx", ".xls", ".xlsb", ".parquet")):
        raise ReadError(f"{file_name} is damaged, or it is not the type its name says.")
    return _read_csv(data)


def _read_parquet(data: bytes) -> Table:
    try:
        frame = pl.read_parquet(io.BytesIO(data))
    except pl.exceptions.PolarsError as error:
        raise ReadError("The Parquet file cannot be read.") from error
    flat = [name for name, kind in frame.schema.items() if not kind.is_nested()]
    return Table(frame.select(flat).with_row_index(ROW, offset=1))


def _read_excel(data: bytes) -> Table:
    try:
        book = fastexcel.read_excel(data)
        sheets = [
            book.load_sheet(i, header_row=None, skip_rows=0, dtypes="string").to_polars()
            for i in range(len(book.sheet_names))
        ]
    except fastexcel.FastExcelError as error:
        raise ReadError("The Excel file cannot be read. It may need a password.") from error
    frame = max(sheets, key=lambda sheet: sheet.height * sheet.width, default=pl.DataFrame())
    if frame.is_empty():
        raise ReadError("The Excel file has no filled sheet.")
    header = find_header([list(row) for row in frame.head(LOOK_AHEAD).iter_rows()])
    names = _unique_names(list(frame.row(header)))
    body = frame.slice(header + 1)
    body.columns = names
    return Table(body.with_row_index(ROW, offset=header + 2))


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _read_csv(data: bytes) -> Table:
    text = _decode(data)
    if "\x00" in text[:10_000]:
        raise ReadError("The file is not a CSV, Excel or Parquet file.")
    lines = text.splitlines()
    top = lines[: LOOK_AHEAD * 2]
    separator = find_separator(top)
    rows = list(csv.reader(top, delimiter=separator))[:LOOK_AHEAD]
    header = find_header([[cell.strip() or None for cell in row] for row in rows])
    names = _unique_names([cell.strip() or None for cell in rows[header]])
    start = 0
    for _ in range(header):
        start = text.index("\n", start) + 1 if "\n" in text else text.index("\r", start) + 1
    body = text[start:]
    if "\n" not in body:
        body = body.replace("\r", "\n")
    try:
        frame = pl.read_csv(
            io.BytesIO(body.encode()),
            separator=separator,
            has_header=False,
            new_columns=names,
            infer_schema=False,
            truncate_ragged_lines=True,
        )
    except pl.exceptions.PolarsError as error:
        raise ReadError("The CSV file cannot be read. A quote mark may be missing.") from error
    return Table(frame.slice(1).with_row_index(ROW, offset=header + 2), separator)


def find_separator(lines: list[str]) -> str:
    """Pick the separator that gives the most lines with the same number of cells."""

    def score(separator: str) -> tuple[int, int]:
        widths = Counter(len(row) for row in csv.reader(lines, delimiter=separator) if row)
        widths.pop(1, None)
        if not widths:
            return (0, 0)
        width, count = max(widths.items(), key=lambda item: (item[1], item[0]))
        return (count, width)

    return max(SEPARATORS, key=score)


def find_header(rows: list[list[str | None]]) -> int:
    """Find the row that holds the column names. Titles above the table are skipped."""
    filled = [sum(cell is not None for cell in row) for row in rows]
    widest = max(filled, default=0)
    for number, row in enumerate(rows):
        words = [cell for cell in row if cell is not None]
        if len(words) >= max(1, 0.6 * widest) and not any(
            re.fullmatch(r"[\d.,\-/: ]+", w) for w in words
        ):
            return number
    raise ReadError("No row with column names was found at the top of the file.")


def _unique_names(cells: list[str | None]) -> list[str]:
    names: list[str] = []
    for number, cell in enumerate(cells, start=1):
        base = " ".join((cell or f"Column {number}").split())
        name, copy = base, 2
        while name in names or name == ROW:
            name, copy = f"{base} ({copy})", copy + 1
        names.append(name)
    return names
