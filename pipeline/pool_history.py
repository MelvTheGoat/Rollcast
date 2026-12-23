"""The history of each public pool as arrays, with one row for each calendar month."""

import datetime as dt
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.typing import NDArray

Array = NDArray[np.float64]
OPEN = 5  # on time, and 30, 60, 90 and 120 or more days late
STATUSES = 7  # the open ones, default, and paid off
DEFAULT, PAID_OFF = 5, 6
TARGETS = ("cash", "defaults", "net_losses")
MONEY = ("loans", "owed", "paid", "principal", "charged_off")


def month_number(day: dt.date) -> int:
    return day.year * 12 + day.month - 1


def month_date(number: int) -> dt.date:
    return dt.date(number // 12, number % 12 + 1, 1)


@dataclass
class History:
    """One pool. Months that are missing hold NaN in the balances and the actual values."""

    cik: int
    lender: str
    first: int  # number of the first month
    loans: Array  # month, status
    balance: Array  # month, status
    moves: dict[str, Array]  # each: month, status before, status after
    actual: dict[str, Array]  # each: month
    charged_off: Array
    recovered: Array

    @property
    def months(self) -> int:
        return len(self.loans)

    @property
    def last(self) -> int:
        return self.first + self.months - 1

    def until(self, month: int) -> "History":
        """The history as it was when this month was the newest one."""
        keep = month - self.first + 1
        return History(
            self.cik,
            self.lender,
            self.first,
            self.loans[:keep],
            self.balance[:keep],
            {name: table[:keep] for name, table in self.moves.items()},
            {name: values[:keep] for name, values in self.actual.items()},
            self.charged_off[:keep],
            self.recovered[:keep],
        )


def read_histories(
    totals: pl.DataFrame, moves: pl.DataFrame, use: set[int] | None = None
) -> Iterator[History]:
    tables = {key[0]: table for key, table in moves.partition_by("cik", as_dict=True).items()}
    for (cik,), table in totals.partition_by("cik", as_dict=True).items():
        if (use is None or cik in use) and cik in tables:
            yield _history(int(str(cik)), table.sort("month"), tables[cik])


def _history(cik: int, totals: pl.DataFrame, moves: pl.DataFrame) -> History:
    numbers = np.array([month_number(day) for day in totals["month"]])
    first, count = int(numbers[0]), int(numbers[-1] - numbers[0] + 1)
    place = numbers - first

    def spread(values: Array) -> Array:
        full = np.full((count, *values.shape[1:]), np.nan)
        full[place] = values
        return full

    def column(name: str) -> Array:
        return totals[name].cast(pl.Float64).to_numpy().copy()

    follows = totals["follows"].to_numpy()
    # Some lenders drop a loan from the file without a word when it is paid off.
    charged_off = column("charged_off") + column("gone_lost")
    recovered = column("recovered")
    # A month after a missing one holds more than one month, so it is not a fair result.
    recovered[~totals["has_recovered"].to_numpy()] = np.nan
    results = {
        "cash": column("paid") + column("gone_paid"),
        "defaults": column("defaults") + column("gone_lost_loans"),
        "net_losses": charged_off - recovered,
    }
    for values in (*results.values(), charged_off, recovered):
        values[~follows] = np.nan
    flow = {name: np.zeros((count, OPEN, STATUSES)) for name in MONEY}
    where = (
        np.array([month_number(day) for day in moves["month"]]) - first,
        moves["before"].to_numpy(),
        moves["status"].to_numpy(),
    )
    for name in MONEY:
        values = moves[name].cast(pl.Float64).fill_null(0).to_numpy()
        flow[name][where] = values if name == "loans" else values / 100
    return History(
        cik,
        str(totals["lender"][0]),
        first,
        spread(np.stack([column(f"loans_{k}") for k in range(OPEN)], axis=1)),
        spread(np.stack([column(f"balance_{k}") for k in range(OPEN)], axis=1)),
        flow,
        {name: spread(values) for name, values in results.items()},
        spread(charged_off),
        spread(recovered),
    )
