"""Train a model on the user's own loans, on their own machine.

Training starts from the built-in model and learns what to add to its scores. So even a small book
can teach it something, and what the book cannot show stays as it was.

The new model must first show that it is better. The last months are hidden, both models learn
from the months before, and both forecast the hidden ones. The new model is kept only if it is
better by more than luck.
"""

import datetime as dt
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import xgboost as xgb
from numpy.typing import NDArray

from rollcast.built_in import (
    LOAN_FACTS,
    MODELS,
    OWN,
    STATUS,
    STATUS_FOR_TIME,
    TIME_FACTS,
    BuiltIn,
    choose,
    in_months,
    load_file,
    loan_facts,
    own_past,
    read,
)
from rollcast.forecast import ForecastError, Learned, actual_flows, learn, run_scenario
from rollcast.loans import STEPS_IN_YEAR, CheckedLoans
from rollcast.moves import OPEN, Numbers, add_next_values, is_last_payment, status_numbers
from rollcast.pack import add_trees, pack, read_booster, split_parts
from rollcast.settings import Settings
from rollcast.trees import STATUSES

A_YEAR = STEPS_IN_YEAR["month"]
SHORTEST = 12  # snapshots
MOST_ROWS = 100_000  # for quiet rows and for the others
PARTS = {"loan": [STATUS, *LOAN_FACTS], "time": [STATUS_FOR_TIME, *TIME_FACTS]}
NAMES = [*PARTS["loan"], *PARTS["time"]]
SETTINGS: dict[str, Any] = {
    "objective": "multi:softprob",
    "eval_metric": "mlogloss",
    "num_class": STATUSES,
    "tree_method": "hist",
    "learning_rate": 0.1,
    "max_leaves": 15,
    "max_depth": 5,
    "min_child_weight": 20,
    "colsample_bytree": 0.8,
    "subsample": 0.8,
    "reg_lambda": 10.0,
    "base_score": 0.0,
    "seed": 7,
    "interaction_constraints": list(PARTS.values()),
}
MOST_ROUNDS = 80
WAIT = 8  # rounds without progress before training stops
CHECKED_SHARE = 0.2  # loans that decide when training stops
LUCK = 2.0  # the gain must be this many times its own uncertainty
CALM = {"unemployment_change": 0.0, "recovery_change": 0.0, "early_payoff_change": 0.0}


@dataclass(frozen=True)
class Test:
    """How both models did on the hidden months."""

    hidden_months: int
    loans: int
    moves: int
    own_error: float  # the average surprise for each move. Lower is better.
    built_in_error: float
    luck: float  # the uncertainty of the difference between the two errors
    kept: bool
    amounts: list[dict[str, Any]]


@dataclass(frozen=True)
class Fitted:
    model: dict[str, Any] | None  # empty if it was not better
    test: dict[str, Any]


def real_moves(loans: pl.DataFrame) -> pl.DataFrame:
    """The facts of each loan in each month, and where the loan went one month later."""
    facts = loan_facts(add_next_values(loans))
    return facts.with_columns(
        status_numbers("next_status").alias("to"), is_last_payment(A_YEAR).alias("last_payment")
    )


def training_rows(facts: pl.DataFrame, random: np.random.Generator) -> pl.DataFrame:
    """Moves as seen from an earlier month, up to a year before."""
    moves = facts.filter(
        (pl.col("place") < OPEN) & pl.col("to").is_not_null() & ~pl.col("last_payment")
    ).select("loan_id", "period", pl.col("place").alias("from"), "to", "months_known")
    quiet = (pl.col("from") == 0) & (pl.col("to") == 0)
    parts = []
    for part in (moves.filter(quiet), moves.filter(~quiet)):
        share = min(1.0, MOST_ROWS / max(1, part.height))
        kept = part.filter(pl.Series(random.random(part.height) < share, dtype=pl.Boolean))
        parts.append(kept.with_columns(weight=pl.lit(1 / share)))
    chosen = pl.concat(parts)
    ahead = np.floor(random.random(chosen.height) * chosen["months_known"].to_numpy())
    chosen = chosen.drop("months_known").with_columns(ahead=pl.Series(ahead.astype(np.int64)))
    seen = facts.filter(pl.col("place") < OPEN).drop("to")
    rows = chosen.with_columns(period=pl.col("period") - pl.col("ahead")).join(
        seen.with_columns(pl.col("period").cast(chosen["period"].dtype)), on=["loan_id", "period"]
    )
    if not rows.height:
        return rows
    return pl.concat(
        in_months(part, int(part["ahead"][0])) for part in rows.partition_by("ahead")
    ).with_columns(
        pl.col("from").cast(pl.Float64).alias(STATUS),
        pl.col("from").cast(pl.Float64).alias(STATUS_FOR_TIME),
    )


def add_to(base: BuiltIn, rows: pl.DataFrame, random: np.random.Generator) -> dict[str, Any]:
    """Learn what to add to the scores of a model. Return the parts of the new model."""
    before, after = rows["from"].to_numpy(), rows["to"].to_numpy()
    weight = rows["weight"].to_numpy()
    scores = base.loan.scores(rows) + base.time.scores(rows)
    # The usual fit to the user's past comes first, so the trees learn only what it cannot do.
    margin = scores + own_past(scores, before, after, weight)[before]
    names = rows["loan_id"].unique().sort()
    checks = names.filter(pl.Series(random.random(len(names)) < CHECKED_SHARE, dtype=pl.Boolean))
    stops = rows["loan_id"].is_in(checks.implode()).to_numpy()
    values = rows.select(NAMES).cast(pl.Float32).to_numpy()

    def data(which: NDArray[np.bool_]) -> xgb.DMatrix:
        return xgb.DMatrix(
            values[which],
            after[which],
            weight=weight[which],
            base_margin=margin[which],
            feature_names=NAMES,
        )

    def train(rounds: int, stop: bool) -> xgb.Booster:
        if not stop:
            return xgb.train(SETTINGS, data(np.ones(len(rows), np.bool_)), rounds)
        watched = [(data(stops), "check")]
        return xgb.train(
            SETTINGS,
            data(~stops),
            rounds,
            evals=watched,
            early_stopping_rounds=WAIT,
            verbose_eval=False,
        )

    rounds = train(MOST_ROUNDS, stop=True).best_iteration + 1
    trees = read_booster(bytes(train(rounds, stop=False).save_raw("json")))
    return {name: pack(NAMES, found) for name, found in split_parts(trees, PARTS).items()}


def _own_model(base: BuiltIn, files: Mapping[str, Any], loans: pl.DataFrame) -> dict[str, Any]:
    """A model file: the built-in trees and the new ones."""
    random = np.random.default_rng(7)
    rows = training_rows(real_moves(loans), random)
    if rows["loan_id"].n_unique() < 50:
        raise ForecastError("There are too few loans with a history to train a model.")
    new = add_to(base, rows, random)
    last: dt.date = loans["snapshot_date"].max()  # type: ignore[assignment]
    return {
        **files,
        "name": "your own loans",
        "learned_from": "your own loans",
        "trained_to": last.isoformat()[:7],
        "loan": add_trees(files["loan"], new["loan"]),
        "time": add_trees(files["time"], new["time"]),
    }


def surprise(learned: Learned, hidden: pl.DataFrame, months: int) -> pl.DataFrame:
    """For each real move in the hidden months, minus the log of the chance it was given."""
    if learned.by_loan is None:
        raise ForecastError("Training needs a built-in model. Do not type in your own moves.")
    moving = learned.by_loan.in_economy(np.zeros(months), 0.0)
    order = learned.open_loans.select("loan_id").with_row_index("place_in_book")
    parts = []
    for step in range(1, months + 1):
        moves = hidden.filter(pl.col("period") == step - months - 1).join(order, on="loan_id")
        place = moves["place_in_book"].to_numpy().astype(np.int64)
        chance: Numbers = moving.at(step, place)[
            np.arange(len(place)), moves["place"].to_numpy(), moves["to"].to_numpy()
        ]
        parts.append(
            moves.select("loan_id", "period").with_columns(
                surprise=pl.Series(-np.log(np.maximum(chance, 1e-6)))
            )
        )
    return pl.concat(parts)


def _amounts(learned: Learned, settings: Settings, months: int) -> dict[str, float]:
    totals, back = run_scenario(learned, {"id": "base", **CALM}, settings, months)
    defaults, returned = sum(totals.defaults[:months]), sum(back[:months])
    paid = sum(totals.principal[:months]) + sum(totals.interest[:months])
    return {"cash": paid + returned, "defaults": defaults, "net_loss": defaults - returned}


def fit_own(checked: CheckedLoans) -> Fitted:
    """Train on the past, test on the hidden months, and train on everything if it was better."""
    loans, settings = checked.loans, checked.settings
    if loans is None:
        raise ForecastError("The loan file has a problem that must be fixed first.")
    if settings["time_step"] != "month":
        raise ForecastError("Training works with monthly snapshots only.")
    if checked.snapshots < SHORTEST:
        raise ForecastError(
            f"Training needs at least {SHORTEST} monthly snapshots. This file has "
            f"{checked.snapshots}."
        )
    base = choose(settings, loans.filter(pl.col("period") == 0))
    if base is None or base.id not in MODELS:
        raise ForecastError("Training needs a built-in model to start from. Check the settings.")
    files = load_file(base.id)
    months = 6 if checked.snapshots >= 18 else 3
    day_of = dict(loans.group_by("period").agg(pl.col("snapshot_date").max()).iter_rows())
    if not set(range(-months, 1)) <= set(day_of):
        raise ForecastError("A recent month is missing, so the new model cannot be tested.")
    past = checked.as_of(day_of[-months]).loans
    if past is None:
        raise ForecastError("The older rows could not be read on their own.")
    usual = learn(past, settings, base)
    mine = learn(past, settings, read(OWN, _own_model(base, files, past)))
    moves = real_moves(loans).filter(
        (pl.col("place") < OPEN) & pl.col("to").is_not_null() & ~pl.col("last_payment")
    )
    both = surprise(mine, moves, months).join(
        surprise(usual, moves, months), on=["loan_id", "period"], suffix="_usual"
    )
    if not both.height:
        raise ForecastError("No loan can be followed through the hidden months.")
    gains = both.group_by("loan_id").agg(
        (pl.col("surprise_usual") - pl.col("surprise")).sum().alias("gain")
    )["gain"]
    luck = float(gains.std() or 0.0) * math.sqrt(len(gains))  # type: ignore[arg-type]
    kept = float(gains.sum()) > LUCK * luck
    known = past.filter(pl.col("period") == 0)["loan_id"]
    real = [actual_flows(loans, known, period, A_YEAR) for period in range(1 - months, 1)]
    forecasts = _amounts(mine, settings, months), _amounts(usual, settings, months)
    test = asdict(
        Test(
            hidden_months=months,
            loans=len(gains),
            moves=both.height,
            own_error=float(both["surprise"].mean()),  # type: ignore[arg-type]
            built_in_error=float(both["surprise_usual"].mean()),  # type: ignore[arg-type]
            luck=luck / both.height,
            kept=kept,
            amounts=[
                {
                    "measure": name,
                    "own_model": forecasts[0][name],
                    "built_in_model": forecasts[1][name],
                    "actual": sum(flow[name] for flow in real),
                }
                for name in ("cash", "defaults", "net_loss")
            ],
        )
    )
    model = {**_own_model(base, files, loans), "test": test} if kept else None
    return Fitted(model, test)


def fit_text(found: Fitted, path: Path) -> str:
    """The outcome of the training as text for people."""
    test = found.test
    names = {"cash": "Cash", "defaults": "Defaults", "net_loss": "Net loss"}
    lines = [
        f"The last {test['hidden_months']} months were hidden from both models, "
        f"with {test['moves']:,} moves of {test['loans']:,} loans.",
        f"Average error for each move: your own model {test['own_error']:.4f}, "
        f"the built-in model {test['built_in_error']:.4f}. Lower is better.",
        f"{'Hidden months':<16}{'Your model':>16}{'Built-in model':>16}{'Real':>16}",
        *(
            f"{names[row['measure']]:<16}{row['own_model']:>16,.0f}"
            f"{row['built_in_model']:>16,.0f}{row['actual']:>16,.0f}"
            for row in test["amounts"]
        ),
    ]
    if test["kept"]:
        lines += [
            f"Your own model is better, so it was trained again with all months: {path}",
            f"Use it with --model {path}. Train again when you have a few more months.",
        ]
    else:
        lines.append(
            "Your own model is not better by more than luck, so no file was written. "
            "The usual forecast already learns from your loans."
        )
    return "\n".join(lines)
