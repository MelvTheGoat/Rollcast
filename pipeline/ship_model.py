"""Write a trained model as the small file that ships with the package and the website."""

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from pipeline.move_model import LOAN_PART, TIME_PART, SplitModel, raw_scores
from rollcast.trees import KINDS, STATUSES, Trees


def _round_down(value: float) -> float:
    """The largest 32-bit number that is not above the limit, so no row changes sides."""
    if value > 3.4e38:
        return float("inf")
    small = np.float32(value)
    return float(np.nextafter(small, np.float32(-np.inf)) if float(small) > value else small)


@dataclass(frozen=True)
class Leaf:
    value: float


@dataclass(frozen=True)
class Split:
    """Rows with a fact up to the limit go left. Rows without the fact go where `if_empty` says."""

    fact: str
    limit: float
    empty_goes_left: bool
    left: "Leaf | Split"
    right: "Leaf | Split"


Tree = Leaf | Split


def facts_used(tree: Tree) -> set[str]:
    if isinstance(tree, Leaf):
        return set()
    return {tree.fact} | facts_used(tree.left) | facts_used(tree.right)


def pack(facts: list[str], by_status: list[list[Tree]]) -> dict[str, Any]:
    """Trees for each next status, as lists of numbers."""
    used = {name for trees in by_status for tree in trees for name in facts_used(tree)}
    facts = [name for name in facts if name in used]
    nodes: dict[str, list[float]] = {name: [] for name in KINDS}
    starts: list[int] = []
    deepest = 0

    def new_node() -> int:
        for column in nodes.values():
            column.append(0)
        nodes["next"][-1] = -1
        return len(nodes["next"]) - 1

    def fill(place: int, tree: Tree, depth: int) -> None:
        nonlocal deepest
        deepest = max(deepest, depth)
        if isinstance(tree, Leaf):
            nodes["value"][place] = tree.value
            return
        nodes["fact"][place] = facts.index(tree.fact)
        nodes["limit"][place] = _round_down(tree.limit)
        nodes["if_empty"][place] = int(tree.empty_goes_left)
        left, _ = new_node(), new_node()
        nodes["next"][place] = left
        fill(left, tree.left, depth + 1)
        fill(left + 1, tree.right, depth + 1)

    for tree in (tree for trees in by_status for tree in trees):
        starts.append(new_node())
        fill(starts[-1], tree, 0)
    packed = {
        name: base64.b64encode(np.array(nodes[name]).astype(kind).tobytes()).decode()
        for name, kind in KINDS.items()
    }
    return {
        "facts": facts,
        "depth": deepest,
        "counts": [len(trees) for trees in by_status],
        "starts": base64.b64encode(np.array(starts, "<i4").tobytes()).decode(),
        **packed,
    }


def pack_model(model: SplitModel) -> dict[str, dict[str, Any]]:
    """The loan part and the time part of a trained model."""
    learner = json.loads(bytes(model.whole.save_raw("json")))["learner"]
    names, trained = learner["feature_names"], learner["gradient_booster"]["model"]

    def read(tree: dict[str, Any], node: int = 0) -> Tree:
        left, right = tree["left_children"][node], tree["right_children"][node]
        limit = np.float32(tree["split_conditions"][node])
        if left < 0:
            return Leaf(float(limit))
        if tree["split_type"][node] != 0:
            raise ValueError("only trees that compare numbers can be packed")
        return Split(
            names[tree["split_indices"][node]],
            # The library sends values below the limit to the left, and we send those up to it.
            float(np.nextafter(limit, np.float32(-np.inf))),
            bool(tree["default_left"][node]),
            read(tree, left),
            read(tree, right),
        )

    parts: dict[str, list[list[Tree]]] = {
        name: [[Leaf(0.0)] for _ in range(STATUSES)] for name in ("loan", "time")
    }
    allowed = {"loan": {names[i] for i in LOAN_PART}, "time": {names[i] for i in TIME_PART}}
    for status, found in zip(trained["tree_info"], trained["trees"], strict=True):
        tree = read(found)
        used = facts_used(tree)
        part = next((name for name, facts in allowed.items() if used <= facts), None)
        if part is None:
            raise ValueError("a tree uses both parts, so the model cannot be split")
        parts[part][status].append(tree)
    # The library adds a fixed value for each status. For a row with no facts at all, the loan part
    # must give the whole score and the time part nothing.
    empty = np.full((1, len(names)), np.nan, np.float32)
    whole = {"loan": raw_scores(model.whole, empty)[0], "time": np.zeros(STATUSES)}
    packed = {}
    for name, by_status in parts.items():
        facts = pack(names, by_status)
        mine = Trees.read(facts).scores(empty[:, : len(facts["facts"])])[0]
        fixed = [Leaf(float(value)) for value in whole[name] - mine]
        packed[name] = pack(names, [[f, *t[1:]] for f, t in zip(fixed, by_status, strict=True)])
    return packed


def write_model(path: Path, parts: dict[str, Any]) -> None:
    path.write_text(json.dumps(parts, indent=1) + "\n", encoding="utf-8")
