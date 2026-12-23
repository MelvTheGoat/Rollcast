"""The monthly move model: the chance that a loan is in each status one month later.

The scores of the model split into two parts that are added up:

    score of a move = part from the facts of the loan + part from time

Both parts know the status the loan is in. So each loan is scored once for each status, the time
part is a small table, and looking 60 months ahead is plain arithmetic. That makes it fast enough
for a browser.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import polars as pl
from numpy.typing import NDArray

from pipeline.move_data import LOAN_FACTS, TIME_FACTS

Floats = NDArray[np.float64]
STATUSES = 7
NAMES = ["status", *LOAN_FACTS, "status_for_time", *TIME_FACTS]
LOAN_PART = list(range(len(LOAN_FACTS) + 1))
TIME_PART = list(range(len(LOAN_FACTS) + 1, len(NAMES)))
SETTINGS: dict[str, Any] = {
    "objective": "multiclass",
    "num_class": STATUSES,
    "learning_rate": 0.12,
    "num_leaves": 31,
    "min_data_in_leaf": 1000,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.7,
    "bagging_freq": 1,
    "lambda_l2": 5.0,
    "max_bin": 127,
    "seed": 7,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}
ROUNDS = 90


def table(rows: pl.DataFrame) -> NDArray[np.float32]:
    """The columns in the order of NAMES. The status is there twice, once for each part."""
    columns = [
        pl.col("status").alias("status_for_time") if n == "status_for_time" else n for n in NAMES
    ]
    return rows.select(columns).cast(pl.Float32).to_numpy()


def train(rows: pl.DataFrame, split: bool = True, rounds: int = ROUNDS) -> lgb.Booster:
    """Learn from weighted rows. Without the split, every fact may work with every other one."""
    settings = dict(SETTINGS)
    if split:
        settings["interaction_constraints"] = [LOAN_PART, TIME_PART]
    weight = rows["weight"].to_numpy()
    data = lgb.Dataset(
        table(rows),
        rows["next_status"].to_numpy(),
        weight=weight,
        feature_name=NAMES,
        params={"max_bin": settings["max_bin"]},
    )
    return lgb.train(settings, data, num_boost_round=rounds)


def raw_scores(model: lgb.Booster, values: NDArray[np.float32]) -> Floats:
    return np.asarray(model.predict(values, raw_score=True), dtype=np.float64)


def chances(scores: Floats) -> Floats:
    top = np.exp(scores - scores.max(axis=-1, keepdims=True))
    result: Floats = top / top.sum(axis=-1, keepdims=True)
    return result


EMPTY_TREE = """num_leaves=1
num_cat=0
split_feature=
split_gain=
threshold=
decision_type=
left_child=
right_child=
leaf_parent=
leaf_value=0
leaf_weight=
leaf_count=
internal_value=
internal_weight=
internal_count=
is_linear=0
shrinkage=1

"""


def _only(model: lgb.Booster, wanted: set[int], constants: bool) -> lgb.Booster:
    """The same model with only the trees that use the wanted columns."""
    text = model.model_to_string()
    head, *trees = re.split(r"(?m)^(?=Tree=\d+$)", text)
    last, tail = trees[-1].split("end of trees", 1)
    trees[-1] = last
    kept = []
    for tree in trees:
        used = {int(k) for k in re.search(r"split_feature=([\d ]*)", tree)[1].split()}  # type: ignore[index]
        if (used and used <= wanted) or (not used and constants):
            kept.append(tree)
        elif used and used & wanted:
            raise ValueError("a tree uses both parts, so the model cannot be split")
        else:
            kept.append(tree.split("\n", 1)[0] + "\n" + EMPTY_TREE)
    head = re.sub(r"(?m)^tree_sizes=.*\n", "", head)
    return lgb.Booster(model_str=head + "".join(kept) + "end of trees" + tail)


@dataclass
class SplitModel:
    """The two parts of a trained model. Their scores add up to the scores of the whole."""

    loan: lgb.Booster
    time: lgb.Booster

    @classmethod
    def of(cls, model: lgb.Booster) -> "SplitModel":
        return cls(_only(model, set(LOAN_PART), True), _only(model, set(TIME_PART), False))

    @classmethod
    def load(cls, path: Path) -> "SplitModel":
        return cls.of(lgb.Booster(model_file=str(path)))
