"""Say in plain words why the built-in model sees more risk in a loan.

One group of facts at a time is set to the value of the middle loan in the book. The more the
risk falls, the more that group of facts explains.
"""

import numpy as np
import polars as pl

from rollcast import spec
from rollcast.built_in import STATUS, BuiltIn, LoanMoves
from rollcast.moves import PAID_OFF, Numbers
from rollcast.values import percent, whole


def _odds_of_getting_worse(scores: Numbers, place: Numbers) -> Numbers:
    """The log of the odds that each loan falls further behind."""
    ahead = np.arange(scores.shape[1])[None]
    worse = (ahead > place[:, None]) & (ahead != PAID_OFF)
    raised = np.exp(scores - scores.max(axis=1, keepdims=True))
    return np.asarray(np.log((raised * worse).sum(axis=1) / (raised * ~worse).sum(axis=1)))


def causes(
    model: BuiltIn, by_loan: LoanMoves, facts: pl.DataFrame, chosen: list[int]
) -> list[list[str]]:
    """The facts that raise the risk of each chosen loan the most, with the largest first."""
    if not chosen:
        return []
    rules = spec.load("reasons")
    rows = facts[chosen].with_columns(pl.col("place").cast(pl.Float64).alias(STATUS))
    place = rows["place"].to_numpy()
    fixed = np.log(by_loan.time[by_loan.kind[chosen, 0], place]) + by_loan.add[place]
    before = _odds_of_getting_worse(model.loan.scores(rows) + fixed, place)
    found: list[list[tuple[float, int, str]]] = [[] for _ in chosen]
    for number, reason in enumerate(rules["reasons"]):
        shown = reason["shown"]
        if facts[shown].is_null().all():
            continue
        usual = {name: facts[name].cast(pl.Float64).median() for name in reason["facts"]}
        changed = rows.with_columns(pl.lit(value).alias(name) for name, value in usual.items())
        after = _odds_of_getting_worse(model.loan.scores(changed) + fixed, place)
        write = percent if reason["kind"] == "share" else whole
        effects = (before - after).tolist()
        known = rows.select(pl.col(shown).cast(pl.Float64), "months_known").rows()
        for mine, effect, (value, months) in zip(found, effects, known, strict=True):
            if effect < rules["smallest_effect"] or value is None or value == usual[shown]:
                continue
            text = reason["text"].format(
                value=write(value), middle=write(usual[shown]), months_known=whole(months)
            )
            mine.append((-effect, number, text))
    return [[text for _, _, text in sorted(mine)] for mine in found]
