"""Turn the ups and downs of past months into a range around the forecast.

Each path picks past months at random and lets the book move as it did in those months. The
spread of many paths gives the range. It covers luck and the changes seen in the file. It does
not cover an economy that the file has never seen.
"""

from dataclasses import dataclass

import numpy as np

from rollcast import spec
from rollcast.moves import DEFAULT, OPEN, PAID_OFF, Moves, Numbers
from rollcast.project import Book, State

NAMES = ("cash", "recoveries", "defaults", "net_loss")


def random_numbers(seed: int, count: int) -> list[float]:
    """The mulberry32 generator. It gives the same numbers in Python and in the browser."""
    result, state = [], seed & 0xFFFFFFFF
    for _ in range(count):
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        t = state
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        result.append(((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296)
    return result


@dataclass(frozen=True)
class Range:
    """How far the low and high ends are from the forecast, for each step."""

    low: dict[str, list[float]]
    high: dict[str, list[float]]
    middle: dict[str, list[float]]

    def around(self, name: str, step: int, value: float) -> tuple[float, float]:
        """The range around a forecast. The spread grows and shrinks with the forecast."""
        middle = self.middle[name][step]
        size = "defaults" if name == "net_loss" else name
        base = self.middle[size][step]
        scale = 1.0
        if name != "net_loss" and base > 0:
            scale = value / base
        low = value + (self.low[name][step] - middle) * scale
        high = value + (self.high[name][step] - middle) * scale
        if name != "net_loss":
            low = max(0.0, low)
        return min(low, value), max(high, value)


def _pool(book: Book) -> tuple[Numbers, Numbers, Numbers, Numbers]:
    start = State.start(book)
    chance, balance = start.chance.sum(axis=0), start.balance.sum(axis=0)
    owed = float(book.balance.sum())
    rate = float((book.balance * book.rate).sum()) / owed if owed else 0.0
    payment = float(book.payment.sum()) / max(1.0, float(chance.sum()))
    return chance, balance, np.array(rate), np.array(payment)


def _path(
    pool: tuple[Numbers, Numbers, Numbers, Numbers],
    tables: list[Numbers],
    payments: Numbers,
    curve: Numbers,
) -> Numbers:
    """Cash, recoveries, defaults and net loss of the whole book, treated as one big loan."""
    chance, balance, rate, payment = pool
    result, failed = np.zeros((4, len(tables))), np.zeros(len(tables))
    for t, table in enumerate(tables):
        parts = chance[:, None] * table
        owed = balance[:, None] * table
        interest = owed * rate
        due = payments * payment * parts[:, : OPEN + 1]
        paid = np.minimum(due, (owed + interest)[:, : OPEN + 1])
        down = np.maximum(paid - payments * interest[:, : OPEN + 1], 0.0)
        down = np.minimum(down, owed[:, : OPEN + 1])
        left = owed[:, : OPEN + 1] - down
        failed[t] = left[:, DEFAULT].sum()
        back = sum(failed[t - age] * curve[age] for age in range(min(t + 1, len(curve))))
        cash = paid.sum() + (owed + interest)[:, PAID_OFF].sum() + back
        result[:, t] = cash, back, failed[t], failed[t] - back
        chance, balance = parts[:, :OPEN].sum(axis=0), left[:, :OPEN].sum(axis=0)
    return result


def quantile(values: list[float], share: float) -> float:
    """The value that a share of the list is below, on a straight line between neighbours."""
    ordered = sorted(values)
    place = share * (len(ordered) - 1)
    low = int(place)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (place - low)


def past_range(book: Book, moves: Moves, curve: Numbers, steps: int, share: float) -> Range | None:
    """Build the range from the months in the file. Fewer than three moves give no range."""
    months = len(moves.by_step)
    if months < 3 or not len(book.balance):
        return None
    tables = []
    for counts in moves.by_step:
        totals = counts.sum(axis=1, keepdims=True)
        tables.append((counts + moves.chance) / (totals + 1))
    pool = _pool(book)
    paths = spec.load("engine")["range_paths"]
    draws = random_numbers(1, paths * steps)
    found = np.zeros((paths, 4, steps))
    for path in range(paths):
        picks = [int(u * months) for u in draws[path * steps : (path + 1) * steps]]
        found[path] = _path(pool, [tables[k] for k in picks], moves.payments, curve)
    tail = (1 - share) / 2
    low, high, middle = {}, {}, {}
    for place, name in enumerate(NAMES):
        columns = [found[:, place, t].tolist() for t in range(steps)]
        low[name] = [quantile(c, tail) for c in columns]
        high[name] = [quantile(c, 1 - tail) for c in columns]
        middle[name] = [sum(c) / len(c) for c in columns]
    return Range(low, high, middle)
