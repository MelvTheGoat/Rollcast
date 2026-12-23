"""Read the totals in a lender's own monthly report and compare them with our sums.

Each lender lays out its report in its own way, so we look for the usual words of each line.
"""

import datetime as dt
import re
from dataclasses import dataclass
from html.parser import HTMLParser

NUMBER = re.compile(r"\(?-?\$?\s*\(?-?\d[\d,]*(?:\.\d+)?\)?%?")
# Long dashes and hard spaces are read as plain ones.
SAME = {0x2013: "-", 0x2014: "-", 0xA0: " "}
BLOCKS = {"tr", "p", "div", "br", "li", "table", "h1", "h2", "h3", "h4"}

LINES = {
    "balance": (
        r"pool balance on the close of the last day of the related collection period",
        r"end of period aggregate principal balance",
        r"(?:ending|end of period) (?:pool|receivables|aggregate|principal)[a-z ]*balance",
        r"pool balance (?:at|as of the) end",
        r"pool balance,? end of (?:the )?(?:collection )?period",
    ),
    "opening": (
        r"pool balance on the close of the last day of the preceding collection period",
        r"beginning of period aggregate principal balance",
        r"(?:beginning|beginning of period) (?:pool|receivables|aggregate|principal)[a-z ]*balance",
        r"pool balance (?:at|as of the) beginning",
        r"pool balance,? beginning of (?:the )?(?:collection )?period",
    ),
    "charged_off": (
        r"defaulted receivables(?: \(charge-offs\))?",
        r"receivables becoming liquidated receivables during period[^$\d]*",
        r"(?:principal balance of )?(?:gross )?charged?[- ]off (?:receivables|contracts|loans)?",
    ),
}
LATE = {
    "late_31_60": r"(?:31|30)\s*(?:-|to)\s*(?:60|59)\s*days",
    "late_61_90": r"(?:61|60)\s*(?:-|to)\s*(?:90|89)\s*days",
    "late_91_120": r"(?:91|90)\s*(?:-|to)\s*(?:120|119)\s*days",
}
PERIOD = re.compile(
    r"collection period(?: ending| end(?: date)?)?:?\s*(?:\S+\s*(?:-|to|through)\s*)?"
    r"(\d{1,2})/(\d{1,2})/(\d{2,4})",
    re.IGNORECASE,
)


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.parts.append("\n" if tag in BLOCKS else " " if tag in {"td", "th"} else "")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain_lines(html: str) -> list[str]:
    """The text of a page, one line for each row of a table."""
    reader = _Text()
    reader.feed(html)
    lines = "".join(reader.parts).translate(SAME).split("\n")
    return [clean for line in lines if (clean := re.sub(r"\s+", " ", line).strip())]


def _value(text: str) -> float:
    digits = float(re.sub(r"[^\d.]", "", text))
    return -digits if "-" in text or "(" in text else digits


@dataclass(frozen=True)
class Report:
    month: dt.date | None
    values: dict[str, float]


def read_report(html: str) -> Report:
    """The month and the totals that could be found. A line that is not there is left out."""
    lines = plain_lines(html)
    whole = "\n".join(lines)
    values: dict[str, float] = {}
    for name, patterns in LINES.items():
        for pattern in patterns:
            found = _after(whole, pattern)
            if found:
                values[name] = max(found, key=abs)
                break
    for name, pattern in LATE.items():
        found = [value for value in _after(whole, pattern) if value > 0]
        if found:
            values[f"{name}_balance"] = max(found)
    if "charged_off" in values:
        values["charged_off"] = abs(values["charged_off"])
    ends = [match.groups() for match in PERIOD.finditer(whole)]
    month = None
    if ends:
        first, _, year = ends[-1]
        month = dt.date(int(year) + (2000 if len(year) == 2 else 0), int(first), 1)
    return Report(month, values)


def _after(text: str, label: str) -> list[float]:
    """The numbers next to a label: on its line, or on the lines after it until the next words."""
    match = re.search(label, text, re.IGNORECASE)
    if not match:
        return []
    rest = text[match.end() : match.end() + 300]
    rest = re.sub(r"^[^\n$\d]*(?:\([^)\n]*\))?", "", rest, count=1)
    found: list[float] = []
    for line in rest.split("\n"):
        words = re.sub(r"[\d,.$()%-]", "", line)
        if re.search(r"[a-zA-Z]{3}", words) and found:
            break
        found += [_value(part) for part in NUMBER.findall(line) if not part.endswith("%")]
    return found


@dataclass(frozen=True)
class Difference:
    name: str
    ours: float
    theirs: float

    @property
    def share(self) -> float:
        return abs(self.ours - self.theirs) / max(abs(self.theirs), 1.0)


# The balance decides whether a pool is used. Small groups may differ more.
LIMITS = {"balance": 0.005, "opening": 0.005}


def compare(ours: dict[str, float], report: Report) -> list[Difference]:
    return [
        Difference(name, ours[name], value)
        for name, value in report.values.items()
        if name in ours and ours[name] is not None
    ]


def matches(differences: list[Difference]) -> bool | None:
    """True if the balances match, False if not, None if the report did not show them."""
    checked = [d.share <= LIMITS[d.name] for d in differences if d.name in LIMITS]
    return all(checked) if checked else None
