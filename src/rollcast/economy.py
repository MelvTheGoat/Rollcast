"""Change a table of moves to fit a better or worse economy."""

import math

import numpy as np

from rollcast import spec
from rollcast.moves import OPEN, PAID_OFF, STEPS_IN_YEAR, Numbers, SameForAll, keep_order
from rollcast.settings import Settings


def unemployment_path(peak: float, steps: int, time_step: str) -> Numbers:
    """The change in unemployment at each step: it rises, stays at its peak, then goes back."""
    months = spec.load("engine")["economy_months"]
    rise, hold, fall = months["rise"], months["hold"], months["fall"]
    at = np.arange(1, steps + 1) * 12 / STEPS_IN_YEAR[time_step]
    return np.asarray(
        peak * np.interp(at, [0, rise, rise + hold, rise + hold + fall], [0, 1, 1, 0])
    )


def get_worse(chance: Numbers, push: float) -> Numbers:
    """Raise the odds that a loan falls further behind. "push" is added to the log of the odds."""
    result = chance.copy()
    for i in range(OPEN):
        worse = slice(i + 1, OPEN + 1)
        share = float(chance[i, worse].sum())
        if not 0 < share < 1:
            continue
        new = share * math.exp(push) / (1 - share + share * math.exp(push))
        scale = np.full(7, (1 - new) / (1 - share))
        scale[worse] = new / share
        result[i] = chance[i] * scale
    return result


def _default_share(chance: Numbers, steps: int) -> float:
    """Chance that a loan that is on time today defaults within some steps."""
    at = np.zeros(OPEN)
    at[0] = 1.0
    failed = 0.0
    for _ in range(steps):
        failed += float(at @ chance[:, OPEN])
        at = at @ chance[:, :OPEN]
    return failed


def push_for_one_point(chance: Numbers, effect: float, time_step: str) -> float:
    """Find the push on each move that lifts defaults over two years by the wanted effect."""
    steps = round(spec.load("engine")["effect_months"] * STEPS_IN_YEAR[time_step] / 12)
    before = _default_share(chance, steps)
    if effect == 0 or before == 0:
        return effect
    wanted = before * math.exp(effect)
    low, high = 0.0, 3.0
    for _ in range(50):
        middle = (low + high) / 2
        if _default_share(get_worse(chance, middle), steps) < wanted:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def change_early_payoff(chance: Numbers, change: float) -> Numbers:
    """Raise or lower early payoffs. The other moves share the difference."""
    paid = chance[:, PAID_OFF]
    new = np.minimum(paid * (1 + change), 1.0)
    others = 1 - paid
    scale = np.divide(1 - new, others, out=np.zeros(OPEN), where=others > 0)
    result = chance * scale[:, None]
    result[:, PAID_OFF] = np.where(others > 0, new, 1.0)
    return np.asarray(result)


def scenario_moves(
    chance: Numbers, weights: Numbers, scenario: Settings, settings: Settings, steps: int
) -> SameForAll:
    """One table of moves for each step of a scenario."""
    start = change_early_payoff(chance, scenario["early_payoff_change"])
    made: dict[float, Numbers] = {}
    pushes = scenario_pushes(chance, scenario, settings, steps).tolist()
    for push in pushes:
        if push not in made:
            made[push] = keep_order(get_worse(start, push), weights)
    return SameForAll([made[push] for push in pushes])


def scenario_pushes(chance: Numbers, scenario: Settings, settings: Settings, steps: int) -> Numbers:
    """What the economy adds to the log of the odds of getting worse, at each step."""
    time_step = settings["time_step"]
    push = push_for_one_point(chance, settings["unemployment_effect"], time_step)
    return push * unemployment_path(scenario["unemployment_change"], steps, time_step)
