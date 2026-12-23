"""Use a model that was trained on public loans, and fit it to the user's own loans.

The model gives each loan a score for each move. A score has three parts that are added up:

    facts of the loan  +  time (age, months left, month of the year)  +  the user's own past

The first part never changes, so a loan is scored once. A worse economy adds to the scores of the
moves that go further behind.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from rollcast import spec
from rollcast.moves import DEFAULT, OPEN, PAID_OFF, Moving, Numbers, status_numbers
from rollcast.settings import Settings
from rollcast.trees import STATUSES, Trees

# What is known about the loan on the forecast date. Each must be possible to work out from a
# lender's own file.
LOAN_FACTS = (
    "score",
    "rate",
    "term",
    "loan_to_value",
    "payment_share",
    "balance_share",
    "worst_3",
    "worst_12",
    "late_months_12",
    "paid_share_3",
    "extended_12",
    "status_at_date",
    "months_known",
)
# What changes with time and is known in advance.
TIME_FACTS = ("age", "months_left", "months_ahead", "season")
AHEAD = 12  # the model learned to look this many months ahead
SCORES = (300, 850)  # the lowest and highest credit score that the model knows
STATUS = "status"
STATUS_FOR_TIME = "status_for_time"


@dataclass(frozen=True)
class Part:
    """One part of the scores: the trees and the facts they use."""

    facts: list[str]
    trees: Trees

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> "Part":
        return cls(data["facts"], Trees.read(data))

    def scores(self, rows: pl.DataFrame) -> Numbers:
        facts = rows.select(self.facts).cast(pl.Float32).to_numpy()
        # A model can use no facts at all. Its table must still have a row for each loan.
        return self.trees.scores(facts.reshape(rows.height, len(self.facts)))

    def for_each_status(self, rows: pl.DataFrame) -> Numbers:
        """Scores as rows by open status by next status."""
        parts = [
            self.scores(
                rows.with_columns(
                    pl.lit(float(place)).alias(STATUS), pl.lit(float(place)).alias(STATUS_FOR_TIME)
                )
            )
            for place in range(OPEN)
        ]
        return np.stack(parts, axis=1)


@dataclass(frozen=True)
class BuiltIn:
    """A model that ships with Rollcast."""

    id: str
    name: str
    learned_from: str
    trained_to: str
    loan: Part
    time: Part
    payments: Numbers
    recovery: Numbers
    words: list[str]


@cache
def load(name: str) -> BuiltIn:
    return read(name, load_file(name))


def load_file(name: str) -> dict[str, Any]:
    text = files("rollcast").joinpath("models", f"{name}.json").read_text(encoding="utf-8")
    result: dict[str, Any] = json.loads(text)
    return result


def read(name: str, data: Mapping[str, Any]) -> BuiltIn:
    return BuiltIn(
        id=name,
        name=data["name"],
        learned_from=data["learned_from"],
        trained_to=data["trained_to"],
        loan=Part.read(data["loan"]),
        time=Part.read(data["time"]),
        payments=np.array(data["payments"], dtype=np.float64),
        recovery=np.array(data["recovery"], dtype=np.float64),
        words=data["words"],
    )


MODELS = ("car_loans", "small_business")
OWN = "own"  # a model that the user trained


def choose(settings: Settings, loans: pl.DataFrame, own: BuiltIn | None = None) -> BuiltIn | None:
    """The model for this book. Typed moves and weekly loans do without one."""
    wanted = settings["built_in_model"]
    if wanted == "none" or settings["typed_moves"] is not None or settings["time_step"] != "month":
        return None
    if own is not None:
        return own
    if wanted != "auto":
        return load(wanted)
    models = [load(name) for name in MODELS]
    return next((model for model in models if is_same_kind(model, loans)), models[0])


class OwnModelError(ValueError):
    """The file is not a model that Rollcast can read."""


def read_own(path: Path) -> BuiltIn:
    """Read a model that the user trained with `rollcast fit`."""
    try:
        return read(OWN, json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError) as error:
        raise OwnModelError(f"{path.name} is not a model made with rollcast fit") from error


def is_same_kind(model: BuiltIn, loans: pl.DataFrame) -> bool:
    """True if most loans are of the kind that the model learned from."""
    names = loans["product_type"].drop_nulls().to_list()
    fits = sum(not set(re.split("[^a-z]+", name.lower())).isdisjoint(model.words) for name in names)
    return 2 * fits > len(names)


def loan_facts(loans: pl.DataFrame) -> pl.DataFrame:
    """The facts that the model uses, for each row. They use the row and the ones before it."""
    rows = loans.sort("loan_id", "period").with_columns(status_numbers().alias("place"))
    late = (pl.col("place") > 0).cast(pl.Float64)
    amount = pl.when(pl.col("original_amount") > 0).then("original_amount")
    value = pl.when(pl.col("collateral_value") > 0).then("collateral_value")
    known = rows["credit_score"].drop_nulls()
    usual = known.len() > 0 and bool(known.is_between(*SCORES).all())
    start, day = pl.col("start_date"), pl.col("snapshot_date")
    age = (day.dt.year() - start.dt.year()) * 12 + (
        day.dt.month().cast(pl.Int32) - start.dt.month().cast(pl.Int32)
    )
    has_paid = pl.col("amount_paid").is_not_null()
    due = pl.when(has_paid).then("scheduled_payment")

    def last(expression: pl.Expr, count: int, how: str) -> pl.Expr:
        rolled = getattr(expression, f"rolling_{how}")(count, min_samples=1)
        return rolled.over("loan_id")  # type: ignore[no-any-return]

    due_3, paid_3 = last(due, 3, "sum"), last(pl.col("amount_paid"), 3, "sum")
    rows = rows.with_columns(age.clip(0).cast(pl.Float64).alias("age"))
    return rows.with_columns(
        (pl.col("credit_score") if usual else pl.lit(None, pl.Float64)).alias("score"),
        pl.col("interest_rate").alias("rate"),
        (pl.col("age") + pl.col("steps_left")).alias("term"),
        (amount / value).clip(0, 5).alias("loan_to_value"),
        (pl.col("scheduled_payment") / amount).alias("payment_share"),
        (pl.col("balance") / amount).alias("balance_share"),
        last(pl.col("place"), 3, "max").alias("worst_3"),
        last(pl.col("place"), 12, "max").alias("worst_12"),
        last(late, 12, "sum").alias("late_months_12"),
        pl.when(due_3 > 0).then((paid_3 / due_3).clip(0, 3)).alias("paid_share_3"),
        last(pl.col("payments_extended"), 12, "sum").alias("extended_12"),
        pl.col("place").alias("status_at_date"),
        (pl.int_range(pl.len()).over("loan_id") + 1).clip(1, 12).alias("months_known"),
        pl.col("steps_left").alias("months_left"),
    )


def in_months(rows: pl.DataFrame, ahead: int) -> pl.DataFrame:
    """The facts that change with time, for the move that starts this many months later."""
    month = pl.col("snapshot_date").dt.month().cast(pl.Int32)
    return rows.with_columns(
        (pl.col("age") + ahead).alias("age"),
        (pl.col("months_left") - ahead).clip(0).alias("months_left"),
        pl.lit(float(min(ahead, AHEAD - 1))).alias("months_ahead"),
        ((month + ahead) % 12 + 1).alias("season"),
    )


def chances(scores: Numbers) -> Numbers:
    """Turn scores into chances that add up to 1."""
    raised = np.exp(scores - scores.max(axis=-1, keepdims=True))
    return np.asarray(raised / raised.sum(axis=-1, keepdims=True))


def own_past(
    scores: Numbers, before: NDArray[np.int64], after: NDArray[np.int64], weight: Numbers
) -> Numbers:
    """What to add to the scores so that the model fits moves that really happened.

    What we aim for lies between the real counts and the model. More loans mean more weight on
    the real counts.
    """
    pull = float(spec.load("engine")["built_in_weight"])
    real = np.zeros((OPEN, STATUSES))
    np.add.at(real, (before, after), weight)
    count = real.sum(axis=1, keepdims=True)

    def expected(add: Numbers) -> Numbers:
        sums = np.zeros((OPEN, STATUSES))
        np.add.at(sums, before, chances(scores + add[before]) * weight[:, None])
        return sums + 1e-9

    add = np.zeros((OPEN, STATUSES))
    start = expected(add)
    share = start / start.sum(axis=1, keepdims=True)
    aim = (real + pull * share) * np.maximum(count, 1e-9) / (count + pull) + 1e-12
    for _ in range(6):
        add += np.log(aim / expected(add))
        add -= (add * aim).sum(axis=1, keepdims=True) / aim.sum(axis=1, keepdims=True)
    add[count[:, 0] == 0] = 0
    return np.clip(add, -6, 6)


def in_order(chance: Numbers) -> Numbers:
    """Make sure that a later loan is never safer than a less late one.

    This is also what makes sure that a worse economy can never lower losses.
    """
    order = [PAID_OFF, 0, 1, 2, 3, 4, DEFAULT]
    at_least = np.cumsum(chance[..., order][..., ::-1], axis=-1)[..., ::-1]
    at_least = np.maximum.accumulate(at_least, axis=-2)
    at_least[..., 0] = 1.0
    result = np.empty_like(chance)
    result[..., order[:-1]] = np.maximum(at_least[..., :-1] - at_least[..., 1:], 0.0)
    result[..., DEFAULT] = at_least[..., -1]
    return result


@dataclass(frozen=True)
class LoanMoves:
    """The chances of each open loan, ready to look ahead.

    All parts are kept as factors, so the next month is found by multiplying.
    """

    loan: Numbers  # loan, status, next status
    time: Numbers  # kind of month, status, next status
    kind: NDArray[np.int64]  # loan, step
    add: Numbers

    def average(self, place: NDArray[np.int64]) -> Numbers:
        """The average table for the first step. An empty status uses all loans."""
        chance = self.in_economy(np.zeros(1), 0.0).at(1)
        rows = []
        for status in range(OPEN):
            mine = chance[place == status] if (place == status).any() else chance
            rows.append(mine[:, status].mean(axis=0))
        return np.stack(rows)

    def in_economy(self, worse: Numbers, payoff: float) -> "ScenarioMoves":
        """`worse` holds, for each step, what is added to the scores of getting worse."""
        behind = np.triu(np.ones((OPEN, STATUSES)), 1)
        behind[:, PAID_OFF] = 0
        factors = np.exp(self.add[None] + worse[:, None, None] * behind)
        factors[:, :, PAID_OFF] *= max(0.0, 1 + payoff)
        return ScenarioMoves(self, factors)


@dataclass(frozen=True)
class ScenarioMoves(Moving):
    """The chances of each loan at each step of one scenario."""

    base: LoanMoves
    factors: Numbers

    @property
    def steps(self) -> int:
        return len(self.factors)

    def at(self, number: int, here: NDArray[np.int64] | None = None) -> Numbers:
        base = self.base
        loan, kind = base.loan, base.kind[:, number - 1]
        if here is not None:
            loan, kind = loan[here], kind[here]
        chance = loan * base.time[kind] * self.factors[number - 1]
        return in_order(chance / chance.sum(axis=-1, keepdims=True))


def thin(rows: pl.DataFrame, calm: int) -> pl.DataFrame:
    """Keep all late loans and an even selection of the ones on time, with their weight."""
    quiet = rows.filter(pl.col("place") == 0)
    late = rows.filter(pl.col("place") > 0).with_columns(weight=pl.lit(1.0))
    every = max(1, -(-quiet.height // calm))
    kept = quiet.gather_every(every)
    share = quiet.height / kept.height if kept.height else 1.0
    return pl.concat([late, kept.with_columns(weight=pl.lit(share))])


def fit(model: BuiltIn, facts: pl.DataFrame, moved: pl.DataFrame, steps: int) -> LoanMoves:
    """Score the open loans and fit the model to the moves in the file.

    `facts` holds the open loans of the last month. `moved` holds earlier rows with the status
    one month later in the column "to".
    """
    add = np.zeros((OPEN, STATUSES))
    if moved.height:
        rows = thin(moved, spec.load("engine")["built_in_rows"])
        rows = in_months(rows, 0).with_columns(
            pl.col("place").alias(STATUS), pl.col("place").alias(STATUS_FOR_TIME)
        )
        add = own_past(
            model.loan.scores(rows) + model.time.scores(rows),
            rows["place"].to_numpy(),
            rows["to"].to_numpy(),
            rows["weight"].to_numpy(),
        )
    names = ["age", "months_left", "months_ahead", "season"]
    # Loans with the same age and months left share their time part.
    pairs = facts.select("snapshot_date", "age", "months_left").unique(maintain_order=True)
    pair = facts.select("snapshot_date", "age", "months_left").join(
        pairs.with_row_index("pair"),
        on=["snapshot_date", "age", "months_left"],
        how="left",
        nulls_equal=True,
        maintain_order="left",
    )["pair"]
    ahead = pl.concat(
        [
            in_months(pairs, step).select(names).with_columns(pl.all().cast(pl.Float64))
            for step in range(steps)
        ]
    )
    # Past the longest loans that the model knows, more months make no difference.
    longest = float(spec.load("engine")["built_in_longest"])
    ahead = ahead.with_columns(pl.col("age", "months_left").clip(0, longest))
    kinds = ahead.unique(maintain_order=True).with_row_index("kind")
    kind = ahead.join(kinds, on=names, how="left", nulls_equal=True, maintain_order="left")
    loan = model.loan.for_each_status(facts)
    time = model.time.for_each_status(kinds)
    return LoanMoves(
        loan=np.exp(loan - loan.max(axis=-1, keepdims=True)),
        time=np.exp(time - time.max(axis=-1, keepdims=True)),
        kind=kind["kind"].to_numpy().astype(np.int64).reshape(steps, pairs.height).T[pair],
        add=add,
    )
