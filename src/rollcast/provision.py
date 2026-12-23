"""Work out how much money to set aside for losses, under IFRS 9 or CECL."""

import numpy as np

from rollcast import spec
from rollcast.moves import DEFAULT, OPEN, STEPS_IN_YEAR, Moving, Numbers
from rollcast.project import Book, State, advance
from rollcast.recovery import OldDefaults
from rollcast.settings import Settings

SWEEP = 6
SMALL = 1e-7  # a loan has ended when less than this share of it is left


def stages(days_late: Numbers, settings: Settings) -> Numbers:
    """The IFRS 9 stage of each open loan, from its days late."""
    rules = settings["provision"]
    return np.asarray(
        1.0 + (days_late >= rules["stage_2_days"]) + (days_late >= rules["stage_3_days"])
    )


def failed_from(settings: Settings) -> int:
    """The first status that is at or past the stage 3 line."""
    line = settings["provision"]["stage_3_days"]
    for place, days in enumerate(settings["late_bands"], start=1):
        if days >= line:
            return place
    return DEFAULT


def lifetime_steps(book: Book, settings: Settings) -> int:
    """Steps until every loan has ended, with extra time for late loans to catch up."""
    engine = spec.load("engine")
    extra = round(engine["extra_months"] * STEPS_IN_YEAR[settings["time_step"]] / 12)
    longest = float(book.steps_left.max()) if len(book.steps_left) else 0.0
    return int(min(longest + extra, engine["last_step"]))


def lost_share(curve: Numbers, rate: Numbers, discount: bool) -> Numbers:
    """The share of a defaulted balance that never comes back, for each loan's own rate."""
    ages = np.arange(len(curve))
    if not discount:
        return np.full(len(rate), 1 - float(curve.sum()))
    unique, place = np.unique(rate, return_inverse=True)
    back = np.array([float((curve * (1 + r) ** -ages).sum()) for r in unique.tolist()])
    return np.asarray(1 - back[place]) if len(unique) else np.zeros(0)


def expected_loss(
    book: Book,
    moving: Moving,
    payments: Numbers,
    curve: Numbers,
    settings: Settings,
    stage: Numbers,
) -> Numbers:
    """The expected loss of each open loan.

    A loan in stage 1 counts the loss from failing in the next 12 months. All others count the loss
    over their whole life.

    A loan fails when it reaches the stage 3 line. The loss is counted in full even if the default
    itself comes later than 12 months from now.
    """
    size = len(book.balance)
    discount = settings["provision"]["discount"] == "loan_rate"
    a_year = round(STEPS_IN_YEAR[settings["time_step"]])
    line = failed_from(settings)
    lost = lost_share(curve, book.rate, discount)
    loss = np.zeros(size)
    short = stage == 1
    healthy = State.start(book)
    failing = State(np.zeros((size, OPEN)), np.zeros((size, OPEN)))
    here = np.arange(size)
    small = SMALL * book.balance
    for number in range(1, moving.steps + 1):
        chance = moving.at(number, here)
        today = (1 + book.rate) ** -number if discount else np.ones(len(here))
        failing, step = advance(book, failing, chance, payments, number)
        loss[here] += step.defaults * today
        if number == a_year + 1:
            healthy.chance[short[here]] = 0.0
            healthy.balance[short[here]] = 0.0
        healthy, step = advance(book, healthy, chance, payments, number)
        loss[here] += step.defaults * today
        if number <= a_year:
            for name in ("chance", "balance"):
                moved, left = getattr(failing, name), getattr(healthy, name)
                moved[:, line:] += left[:, line:]
                left[:, line:] = 0.0
        if number % SWEEP == 0:
            # Leave out loans that have ended. This only saves time.
            going = healthy.balance.sum(axis=1) + failing.balance.sum(axis=1) > small[here]
            here, book = here[going], book.only(going)
            healthy, failing = healthy.only(going), failing.only(going)
            if not len(here):
                break
    return loss * lost


def old_default_loss(old: OldDefaults, curve: Numbers, discount: bool) -> float:
    """What will be lost on loans in default that are still on the books."""
    total = 0.0
    for lost, age, balance, rate in zip(
        old.lost.tolist(), old.age.tolist(), old.balance.tolist(), old.rate.tolist(), strict=True
    ):
        if balance <= 0:
            continue
        later = np.arange(int(age) + 1, len(curve))
        today = (1 + rate) ** -(later - age) if discount else np.ones(len(later))
        total += max(0.0, balance - lost * float((curve[later] * today).sum()))
    return total
