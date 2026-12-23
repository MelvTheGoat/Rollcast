"""The monthly move model: the chance that a loan is in each status one month later.

The scores of the model split into two parts that are added up:

    score of a move = part from the facts of the loan + part from time

Both parts know the status the loan is in. So each loan is scored once for each status, the time
part is a small table, and looking 60 months ahead is plain arithmetic. That makes it fast enough
for a browser.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import xgboost as xgb
from numpy.typing import NDArray

from pipeline.move_data import LOAN_FACTS, TIME_FACTS

Floats = NDArray[np.float64]
STATUSES = 7
NAMES = ["status", *LOAN_FACTS, "status_for_time", *TIME_FACTS]
LOAN_PART = list(range(len(LOAN_FACTS) + 1))
TIME_PART = list(range(len(LOAN_FACTS) + 1, len(NAMES)))
BINS = 128
SETTINGS: dict[str, Any] = {
    "objective": "multi:softprob",
    "num_class": STATUSES,
    "tree_method": "hist",
    "grow_policy": "lossguide",
    "learning_rate": 0.12,
    "max_leaves": 31,
    "max_depth": 7,
    "min_child_weight": 100,
    "colsample_bytree": 0.8,
    "subsample": 0.7,
    "reg_lambda": 5.0,
    "max_bin": BINS,
    "seed": 7,
}
ROUNDS = 90


def table(rows: pl.DataFrame) -> NDArray[np.float32]:
    """The columns in the order of NAMES. The status is there twice, once for each part."""
    columns = [
        pl.col("status").alias("status_for_time") if n == "status_for_time" else n for n in NAMES
    ]
    return rows.select(columns).cast(pl.Float32).to_numpy()


def train(rows: pl.DataFrame, split: bool = True, rounds: int = ROUNDS) -> xgb.Booster:
    """Learn from weighted rows. Without the split, every fact may work with every other one."""
    settings = dict(SETTINGS)
    if split:
        settings["interaction_constraints"] = [
            [NAMES[i] for i in part] for part in (LOAN_PART, TIME_PART)
        ]
    data = xgb.QuantileDMatrix(
        table(rows),
        rows["next_status"].to_numpy(),
        weight=rows["weight"].to_numpy(),
        feature_names=NAMES,
        max_bin=BINS,
    )
    return xgb.train(settings, data, num_boost_round=rounds)


def raw_scores(model: xgb.Booster, values: NDArray[np.float32]) -> Floats:
    found = model.inplace_predict(values, predict_type="margin", validate_features=False)
    return np.asarray(found, dtype=np.float64).reshape(len(values), STATUSES)


def chances(scores: Floats) -> Floats:
    top = np.exp(scores - scores.max(axis=-1, keepdims=True))
    result: Floats = top / top.sum(axis=-1, keepdims=True)
    return result


@dataclass
class SplitModel:
    """A trained model whose score is one part from the loan plus one part from time.

    No tree uses facts of both parts. So a part is found by leaving the facts of the other part
    empty. What the trees say for a row with no facts at all belongs to the loan part.
    """

    whole: xgb.Booster

    @classmethod
    def load(cls, path: Path) -> "SplitModel":
        return cls(xgb.Booster({"nthread": 2}, model_file=path))

    def save(self, path: Path) -> None:
        self.whole.save_model(path)

    def loan_scores(self, values: NDArray[np.float32]) -> Floats:
        return raw_scores(self.whole, _without(values, TIME_PART))

    def time_scores(self, values: NDArray[np.float32]) -> Floats:
        nothing = np.full((1, len(NAMES)), np.nan, np.float32)
        return raw_scores(self.whole, _without(values, LOAN_PART)) - raw_scores(self.whole, nothing)


def _without(values: NDArray[np.float32], columns: list[int]) -> NDArray[np.float32]:
    kept = values.copy()
    kept[:, columns] = np.nan
    return kept
