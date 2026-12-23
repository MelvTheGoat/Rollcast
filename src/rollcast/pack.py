"""Write trees as the small file that both engines read.

Trees come from a trained booster or are written by hand.
"""

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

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


def _text(values: NDArray[Any], kind: str) -> str:
    return base64.b64encode(values.astype(kind).tobytes()).decode()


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
    packed = {name: _text(np.array(nodes[name]), kind) for name, kind in KINDS.items()}
    return {
        "facts": facts,
        "depth": deepest,
        "counts": [len(trees) for trees in by_status],
        "starts": _text(np.array(starts), "<i4"),
        **packed,
    }


def read_booster(saved: bytes) -> list[tuple[int, Tree]]:
    """The trees in a booster saved as JSON, each with the next status it adds to."""
    learner = json.loads(saved)["learner"]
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

    pairs = zip(trained["tree_info"], trained["trees"], strict=True)
    return [(status, read(tree)) for status, tree in pairs]


def split_parts(
    trees: list[tuple[int, Tree]], parts: Mapping[str, list[str]]
) -> dict[str, list[list[Tree]]]:
    """Sort trees by the part of the score they belong to, and then by next status."""
    result: dict[str, list[list[Tree]]] = {
        name: [[Leaf(0.0)] for _ in range(STATUSES)] for name in parts
    }
    for status, tree in trees:
        used = facts_used(tree)
        part = next((name for name, facts in parts.items() if used <= set(facts)), None)
        if part is None:
            raise ValueError("a tree uses both parts, so the model cannot be split")
        result[part][status].append(tree)
    return result


def add_trees(first: Mapping[str, Any], second: Mapping[str, Any]) -> dict[str, Any]:
    """One list of trees whose scores are the sum of the scores of two lists."""
    facts = [*first["facts"], *(name for name in second["facts"] if name not in first["facts"])]
    one, two = Trees.read(first), Trees.read(second)
    places = np.array([facts.index(name) for name in second["facts"]] or [0])
    shift = len(one.fact)
    nodes = {name: [getattr(one, name), getattr(two, name)] for name in KINDS}
    nodes["fact"][1] = np.where(two.next < 0, 0, places[np.minimum(two.fact, len(places) - 1)])
    nodes["next"][1] = np.where(two.next < 0, two.next, two.next + shift)
    starts: list[NDArray[Any]] = []
    at_one, at_two = 0, 0
    for count_one, count_two in zip(one.counts, two.counts, strict=True):
        starts += [one.starts[at_one : at_one + count_one]]
        starts += [two.starts[at_two : at_two + count_two] + shift]
        at_one, at_two = at_one + count_one, at_two + count_two
    return {
        "facts": facts,
        "depth": max(one.depth, two.depth),
        "counts": [a + b for a, b in zip(one.counts, two.counts, strict=True)],
        "starts": _text(np.concatenate(starts), "<i4"),
        **{name: _text(np.concatenate(nodes[name]), kind) for name, kind in KINDS.items()},
    }


def write_model(path: Path, parts: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(parts, indent=1) + "\n", encoding="utf-8")
