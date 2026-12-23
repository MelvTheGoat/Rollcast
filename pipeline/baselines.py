"""Three simple forecasts for a pool. A better model must beat them.

average_moves      the table of average monthly moves over the whole history of the pool
last_three_months  the same table, from the last three months only
loss_curve         the usual path of older pools of the same lender, moved up or down to fit
"""

from collections import defaultdict
from collections.abc import Iterable

import numpy as np

from pipeline.pool_history import DEFAULT, OPEN, TARGETS, Array, History

Forecast = dict[str, Array]  # each target, for each month from the first forecast month
MONTHS_NEEDED = 3
RECENT = 6  # months of recoveries. Of 3, 6, 12 and all months, 6 gave the smallest errors
MOST_BACK = 1.5
AGES = 160  # months. No pool lives longer
EVERYONE = ""


def _share(top: Array, bottom: Array) -> Array:
    return np.divide(top, bottom, out=np.zeros(np.broadcast(top, bottom).shape), where=bottom > 0)


def from_moves(history: History, skip: int, months: int, last: int | None, back: float) -> Forecast:
    """Move the pool along with average moves. `last` limits how many past months are used."""
    window = slice(None) if last is None else slice(-last, None)
    sums = {name: table[window].sum(axis=0) for name, table in history.moves.items()}
    by_count = _share(sums["loans"], sums["loans"].sum(axis=1, keepdims=True))
    by_money = _share(sums["owed"], sums["owed"].sum(axis=1, keepdims=True))
    # A late group that was empty until now: its loans stay as they are.
    for place in range(OPEN):
        if sums["loans"][place].sum() == 0:
            by_count[place, place] = by_money[place, place] = 1.0
    paid = _share(sums["paid"].sum(axis=1), sums["owed"].sum(axis=1))
    kept = 1 - np.clip(_share(sums["principal"], sums["owed"]), 0, 1)[:, :OPEN]
    lost = _share(sums["charged_off"][:, DEFAULT], sums["owed"][:, DEFAULT])
    lost[sums["owed"][:, DEFAULT] == 0] = 1.0
    newest = np.flatnonzero(np.isfinite(history.loans[:, 0]))[-1]
    loans, balance = history.loans[newest].copy(), history.balance[newest].copy()
    skip += history.months - 1 - int(newest)
    result = {name: np.zeros(months) for name in TARGETS}
    for step in range(-skip, months):
        if step >= 0:
            result["cash"][step] = balance @ paid
            result["defaults"][step] = loans @ by_count[:, DEFAULT]
            result["net_losses"][step] = (balance * by_money[:, DEFAULT]) @ lost * (1 - back)
        loans = loans @ by_count[:, :OPEN]
        balance = balance @ (by_money[:, :OPEN] * kept)
    return result


def _starting_size(pool: History) -> dict[str, float]:
    balance, loans = float(np.nansum(pool.balance[0])), float(np.nansum(pool.loans[0]))
    return {"cash": max(balance, 1.0), "defaults": max(loans, 1.0), "net_losses": max(balance, 1.0)}


class Curves:
    """Sums by pool age, for each unit of the starting balance or number of loans."""

    def __init__(self) -> None:
        self.total = {name: np.zeros(AGES) for name in TARGETS}
        self.pools = {name: np.zeros(AGES) for name in TARGETS}

    def add(self, pool: History, sign: int = 1) -> None:
        size = _starting_size(pool)
        count = min(pool.months, AGES)
        for name in TARGETS:
            values = pool.actual[name][:count] / size[name]
            self.total[name][:count] += sign * np.nan_to_num(values)
            self.pools[name][:count] += sign * np.isfinite(values)

    def mean(self, name: str) -> Array:
        return _share(self.total[name], np.maximum(self.pools[name], 0))


def from_curve(
    history: History, skip: int, months: int, own: Curves, everyone: Curves
) -> Forecast | None:
    """Follow the older pools of the lender, or of all lenders if there are fewer than two."""
    age = history.months
    end = age + skip + months
    if end > AGES:
        return None
    result = {}
    size = _starting_size(history)
    for name in TARGETS:
        usable = own.pools[name][:end] >= 2
        if (~usable & (everyone.pools[name][:end] < 2))[1:].any():
            return None
        curve = np.where(usable, own.mean(name)[:end], everyone.mean(name)[:end]) * size[name]
        mine = history.actual[name]
        known = np.isfinite(mine)
        # Early on there is little to go by, so the scale starts at 1 and moves slowly.
        prior = float(curve.sum()) * 0.1
        expected = float(curve[:age][known].sum()) + prior
        scale = (float(mine[known].sum()) + prior) / expected if expected > 0 else 1.0
        result[name] = np.maximum(curve[age + skip : end] * max(scale, 0.0), 0)
    return result


class Snapshot:
    """All pools as they were known in one month, with the sums that the forecasts share."""

    def __init__(self, histories: Iterable[History], newest: int) -> None:
        self.newest = newest
        self.pools = [h.until(newest) for h in histories if h.first <= newest]
        self.curves: dict[str, Curves] = defaultdict(Curves)
        self.money: dict[str, Array] = defaultdict(lambda: np.zeros(2))
        self._own = {}
        for pool in self.pools:
            known = np.isfinite(pool.recovered) & np.isfinite(pool.charged_off)
            back, lost = pool.recovered[known], pool.charged_off[known]
            money = np.array([back.sum(), lost.sum()])
            recent = slice(-RECENT, None)
            self._own[pool.cik] = [np.array([back[recent].sum(), lost[recent].sum()]), money]
            for group in (pool.lender, EVERYONE):
                self.curves[group].add(pool)
                self.money[group] += money

    def recovery_share(self, pool: History) -> float:
        """What came back for each 1 charged off, from the pool, its lender or all pools.

        Money comes back months after a loss. So the last months of a pool say more about its next
        months than its whole life does. The share can be above 1 when an old pool has few new
        losses.
        """
        for back, lost in (
            *self._own[pool.cik],
            self.money[pool.lender],
            self.money[EVERYONE],
        ):
            if lost > 0 and back > 0:
                return float(min(back / lost, MOST_BACK))
        return 0.0

    def forecasts(self, pool: History, skip: int, months: int) -> dict[str, Forecast]:
        """All three forecasts. `skip` counts the months between the newest data and the first."""
        seen = int((pool.moves["loans"].sum(axis=(1, 2)) > 0).sum())
        if seen < MONTHS_NEEDED:
            return {}
        back = self.recovery_share(pool)
        result = {
            "average_moves": from_moves(pool, skip, months, None, back),
            "last_three_months": from_moves(pool, skip, months, 3, back),
        }
        own = self.curves[pool.lender]
        own.add(pool, -1)
        curve = from_curve(pool, skip, months, own, self.curves[EVERYONE])
        own.add(pool)
        if curve:
            result["loss_curve"] = curve
        return result
