"""Turn a trained model into the small file that ships with the package and the website."""

from typing import Any

import numpy as np

from pipeline.move_model import LOAN_PART, NAMES, TIME_PART, SplitModel, raw_scores
from rollcast.pack import Leaf, pack, read_booster, split_parts
from rollcast.trees import STATUSES, Trees

PARTS = {"loan": [NAMES[i] for i in LOAN_PART], "time": [NAMES[i] for i in TIME_PART]}


def pack_model(model: SplitModel) -> dict[str, dict[str, Any]]:
    """The loan part and the time part of a trained model."""
    parts = split_parts(read_booster(bytes(model.whole.save_raw("json"))), PARTS)
    # The library adds a fixed value for each status. For a row with no facts at all, the loan part
    # must give the whole score and the time part nothing.
    empty = np.full((1, len(NAMES)), np.nan, np.float32)
    whole = {"loan": raw_scores(model.whole, empty)[0], "time": np.zeros(STATUSES)}
    packed = {}
    for name, by_status in parts.items():
        facts = pack(NAMES, by_status)
        mine = Trees.read(facts).scores(empty[:, : len(facts["facts"])])[0]
        fixed = [Leaf(float(value)) for value in whole[name] - mine]
        packed[name] = pack(NAMES, [[f, *t[1:]] for f, t in zip(fixed, by_status, strict=True)])
    return packed
