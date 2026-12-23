"""Move every loan forward step by step and add up the money.

For each loan we keep, for each open status, the chance that the loan is there and the balance
expected there. One step is then simple arithmetic.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from rollcast.moves import DEFAULT, OPEN, PAID_OFF, Numbers

Mask = NDArray[np.bool_]


@dataclass(frozen=True)
class Book:
    """The open loans on the report date. Each list has one value for each loan."""

    balance: Numbers
    rate: Numbers
    payment: Numbers
    steps_left: Numbers
    status: Numbers

    def only(self, wanted: Mask) -> "Book":
        """The loans that are wanted, and no others."""
        return Book(
            self.balance[wanted],
            self.rate[wanted],
            self.payment[wanted],
            self.steps_left[wanted],
            self.status[wanted],
        )


@dataclass
class State:
    """Chance and expected balance of each loan in each open status."""

    chance: Numbers
    balance: Numbers

    @classmethod
    def start(cls, book: Book) -> "State":
        chance = (book.status[:, None] == np.arange(OPEN)).astype(np.float64)
        return cls(chance, chance * book.balance[:, None])

    def only(self, wanted: Mask) -> "State":
        """The loans that are wanted, and no others."""
        return State(self.chance[wanted], self.balance[wanted])


@dataclass(frozen=True)
class Step:
    """What happens to each loan in one step."""

    principal: Numbers
    interest: Numbers
    defaults: Numbers
    default_chance: Numbers


@dataclass
class Totals:
    """Money for the whole book, one value for each step."""

    principal: list[float] = field(default_factory=list)
    interest: list[float] = field(default_factory=list)
    defaults: list[float] = field(default_factory=list)
    default_count: list[float] = field(default_factory=list)
    balance: list[float] = field(default_factory=list)


def advance(
    book: Book, state: State, chance: Numbers, payments: Numbers, number: int
) -> tuple[State, Step]:
    """Move every loan by one step. "number" is 1 for the first step after the report date."""
    size = len(book.balance)
    after = State(np.zeros((size, OPEN)), np.zeros((size, OPEN)))
    principal, interest = np.zeros(size), np.zeros(size)
    defaults, default_chance = np.zeros(size), np.zeros(size)
    ends_now = book.steps_left == number
    for i in range(OPEN):
        if not state.chance[:, i].any():
            continue
        for j in range(7):
            if chance[i, j] == 0:
                continue
            part = state.chance[:, i] * chance[i, j]
            owed = state.balance[:, i] * chance[i, j]
            full_interest = owed * book.rate
            if j == PAID_OFF:
                principal += owed
                interest += full_interest
                continue
            paid = payments[i, j] * book.payment * part
            paid_interest = np.minimum(paid, payments[i, j] * full_interest)
            paid_down = np.minimum(paid - paid_interest, owed)
            if j == DEFAULT:
                principal += paid_down
                interest += paid_interest
                defaults += owed - paid_down
                default_chance += part
                continue
            # The last payment clears the loan. So does the end date of a loan that is on time.
            clears = paid >= (owed + full_interest) * (1 - 1e-9)
            if i == 0 and j == 0:
                clears = clears | ends_now
            principal += np.where(clears, owed, paid_down)
            interest += np.where(clears, full_interest, paid_interest)
            after.chance[:, j] += np.where(clears, 0.0, part)
            after.balance[:, j] += np.where(clears, 0.0, owed - paid_down)
    return after, Step(principal, interest, defaults, default_chance)


def project(book: Book, tables: Sequence[Numbers], payments: Numbers) -> Totals:
    """Run the book through one table of moves for each step and add up the money."""
    state, totals = State.start(book), Totals()
    for number, chance in enumerate(tables, start=1):
        state, step = advance(book, state, chance, payments, number)
        totals.principal.append(float(step.principal.sum()))
        totals.interest.append(float(step.interest.sum()))
        totals.defaults.append(float(step.defaults.sum()))
        totals.default_count.append(float(step.default_chance.sum()))
        totals.balance.append(float(state.balance.sum()))
    return totals
