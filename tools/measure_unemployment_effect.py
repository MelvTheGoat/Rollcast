"""Measure how much US consumer loan losses rise with unemployment.

Reads two public files from the Federal Reserve: charge-off rates at all commercial banks, and the
history that comes with the 2026 stress test. Then it fits a straight line through yearly changes:
the change in the log of the charge-off rate against the change in unemployment, in points.

Run: uv run python -m tools.measure_unemployment_effect
"""

import csv
import html
import io
import math
import re
import urllib.request

RATES = "https://www.federalreserve.gov/releases/chargeoff/chgallsa.htm"
HISTORY = "https://www.federalreserve.gov/supervisionreg/files/2026_Final_Historic_Domestic.csv"
COLUMNS = {"All consumer loans": 5, "Credit cards": 6, "Other consumer loans": 7}
# Help payments held losses down while unemployment jumped, so these years say little.
UNUSUAL = {2020, 2021, 2022}

Quarter = tuple[int, int]


def read_rates(page: str) -> dict[Quarter, list[str]]:
    """The rows of the table, one for each quarter."""
    rows = {}
    for row in re.findall(r"(?s)<tr.*?</tr>", page):
        cells = re.findall(r"(?s)<t[dh].*?</t[dh]>", row)
        texts = [html.unescape(re.sub("<[^>]+>", "", cell)).strip() for cell in cells]
        if texts and (found := re.fullmatch(r"(\d{4}):(\d)", texts[0])):
            rows[(int(found[1]), int(found[2]))] = texts
    return rows


def read_unemployment(text: str) -> dict[Quarter, float]:
    """Unemployment in percent for each quarter."""
    return {
        (int(row["Date"][:4]), int(row["Date"][-1])): float(row["Unemployment rate"])
        for row in csv.DictReader(io.StringIO(text))
    }


def slope(points: list[tuple[float, float]]) -> float:
    """The slope of the best straight line."""
    x_mean = sum(x for x, _ in points) / len(points)
    y_mean = sum(y for _, y in points) / len(points)
    above = sum((x - x_mean) * (y - y_mean) for x, y in points)
    return above / sum((x - x_mean) ** 2 for x, _ in points)


def yearly_changes(
    rates: dict[Quarter, float], unemployment: dict[Quarter, float], left_out: set[int]
) -> list[tuple[float, float]]:
    """For each quarter, the change over one year in unemployment and in the log of the rate."""
    points = []
    for (year, quarter), rate in sorted(rates.items()):
        now, before = (year, quarter), (year - 1, quarter)
        if year in left_out or before not in rates or not {now, before} <= unemployment.keys():
            continue
        change = unemployment[now] - unemployment[before]
        points.append((change, math.log(rate / rates[before])))
    return points


def _get(address: str) -> str:
    request = urllib.request.Request(address, headers={"User-Agent": "rollcast"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
        return str(answer.read().decode("utf-8", errors="replace"))


def main() -> None:
    rows, unemployment = read_rates(_get(RATES)), read_unemployment(_get(HISTORY))
    print(f"{len(rows)} quarters, {min(rows)[0]} to {max(rows)[0]}")
    for name, column in COLUMNS.items():
        rates = {q: float(r[column]) for q, r in rows.items() if re.fullmatch(r"[\d.]+", r[column])}
        for label, left_out in (("without 2020 to 2022", UNUSUAL), ("all years", set[int]())):
            points = yearly_changes(rates, unemployment, left_out)
            print(f"{name}, {label}: {slope(points):.3f} from {len(points)} quarters")


if __name__ == "__main__":
    main()
