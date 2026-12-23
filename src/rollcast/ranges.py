"""Put a likely range around the forecast. It adds up three reasons to be wrong:

1. Months differ. Each of many paths picks past months at random and lets the book move as it did
   in those months. The spread of the paths shows how much the months in the file differ.
2. Loans are few. If one default is expected, none or two are just as normal. This matters most
   for a small book, or one with a few large loans.
3. Forecasts of this kind are usually off by some share, even for a large book, because the coming
   year is not like the last one. The share was measured on public loans.
"""

import math
from dataclasses import dataclass

import numpy as np

from rollcast import spec
from rollcast.moves import DEFAULT, OPEN, PAID_OFF, Moves, Numbers
from rollcast.project import Book, State

NAMES = ("cash", "recoveries", "defaults", "net_loss")
MEASURED_AT = 0.8  # the usual error holds this share of the results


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


def usual_error(name: str, step: int, a_year: float) -> float:
    """The usual error as a share. It grows from the first step until it stays the same."""
    engine = spec.load("engine")
    first, later = engine["range_usual_error"][name]
    grows = engine["range_grows_months"] * a_year / 12 - 1
    return float(first + (later - first) * min(1.0, step / grows))


def normal_limit(share: float) -> float:
    """How many standard deviations hold this share of a bell curve. Good to three digits."""
    t = math.sqrt(-2 * math.log((1 - share) / 2))
    top = 2.515517 + t * (0.802853 + t * 0.010328)
    return t - top / (1 + t * (1.432788 + t * (0.189269 + t * 0.001308)))


@dataclass(frozen=True)
class Parts:
    """The three reasons to be wrong, in money. The first can differ to each side."""

    months_low: float
    months_high: float
    luck: float  # one standard deviation
    level: float  # what the usual error is a share of


@dataclass(frozen=True)
class Range:
    share: float
    a_year: float  # steps in a year
    # How far the low and high ends of the paths are from their middle, for each step.
    low: dict[str, list[float]]
    high: dict[str, list[float]]
    middle: dict[str, list[float]]
    paid_off: list[float]
    loan: float  # the balance of the loan that a random unit of money belongs to

    def parts(self, name: str, step: int, values: dict[str, float]) -> Parts:
        """What makes this forecast uncertain. "values" are all forecasts of the step."""
        value, middle = values[name], self.middle[name][step]
        scale = value / middle if name != "net_loss" and middle > 0 else 1.0
        # Money that moves with whole loans, not as a small part of each one.
        lumps = {
            "cash": self.paid_off[step] * scale + values["recoveries"],
            "recoveries": values["recoveries"],
            "defaults": values["defaults"],
            "net_loss": values["defaults"] + values["recoveries"],
        }[name]
        return Parts(
            (middle - self.low[name][step]) * scale,
            (self.high[name][step] - middle) * scale,
            math.sqrt(max(lumps, 0.0) * self.loan),
            values["defaults"] if name == "net_loss" else value,
        )

    def around(self, name: str, step: int, values: dict[str, float]) -> tuple[float, float]:
        """The low and high end for one forecast."""
        parts = self.parts(name, step, values)
        limit = normal_limit(self.share)
        usual = usual_error(name, step, self.a_year) * parts.level
        rest = (limit * parts.luck) ** 2 + (limit / normal_limit(MEASURED_AT) * usual) ** 2
        value = values[name]
        low = value - math.sqrt(parts.months_low**2 + rest)
        high = value + math.sqrt(parts.months_high**2 + rest)
        return low if name == "net_loss" else max(0.0, low), high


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
    """The book as one big loan: cash, recoveries, defaults, net loss, and loans paid off early."""
    chance, balance, rate, payment = pool
    result, failed = np.zeros((5, len(tables))), np.zeros(len(tables))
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
        whole = (owed + interest)[:, PAID_OFF].sum()
        result[:, t] = paid.sum() + whole + back, back, failed[t], failed[t] - back, whole
        chance, balance = parts[:, :OPEN].sum(axis=0), left[:, :OPEN].sum(axis=0)
    return result


def quantile(values: list[float], share: float) -> float:
    """The value that a share of the list is below, on a straight line between neighbours."""
    ordered = sorted(values)
    place = share * (len(ordered) - 1)
    low = int(place)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (place - low)


def past_range(
    book: Book, moves: Moves, curve: Numbers, steps: int, share: float, a_year: float
) -> Range | None:
    """Build the range from the months in the file. Without two moves there is no range."""
    months = len(moves.by_step)
    if months < 2 or not len(book.balance):
        return None
    tables = []
    for counts in moves.by_step:
        totals = counts.sum(axis=1, keepdims=True)
        tables.append((counts + moves.chance) / (totals + 1))
    pool = _pool(book)
    paths = spec.load("engine")["range_paths"]
    draws = random_numbers(1, paths * steps)
    found = np.zeros((paths, 5, steps))
    for path in range(paths):
        picks = [int(u * months) for u in draws[path * steps : (path + 1) * steps]]
        found[path] = _path(pool, [tables[k] for k in picks], moves.payments, curve)
    tail = (1 - share) / 2
    low, high, middle = {}, {}, {}
    for place, name in enumerate(NAMES):
        columns = [found[:, place, t].tolist() for t in range(steps)]
        middle[name] = [sum(c) / len(c) for c in columns]
        low[name] = [min(quantile(c, tail), m) for c, m in zip(columns, middle[name], strict=True)]
        high[name] = [
            max(quantile(c, 1 - tail), m) for c, m in zip(columns, middle[name], strict=True)
        ]
    owed = float(book.balance.sum())
    return Range(
        share,
        a_year,
        low,
        high,
        middle,
        paid_off=[float(v) for v in found[:, 4].mean(axis=0)],
        loan=float((book.balance**2).sum()) / owed if owed else 0.0,
    )
