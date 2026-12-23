"""Read and use a trained model. It is a list of small decision trees.

The website reads the same file. Numbers are stored with 32 bits, and the sums use 64 bits, so
both engines give the same scores.
"""

import base64
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from rollcast.moves import Numbers

STATUSES = 7
ROWS_AT_ONCE = 4096
KINDS = {"fact": "<u1", "limit": "<f4", "if_empty": "<u1", "next": "<i4", "value": "<f4"}


@dataclass(frozen=True)
class Trees:
    """All trees in one list of nodes.

    A node compares one fact with a limit. A value up to the limit goes to node `next`, and a
    larger one goes to the node after that. An empty fact goes to the first one if `if_empty` is
    1. A node that ends a tree points to itself and holds a value. `starts` has the first node of
    each tree, and `counts` has the number of trees for each status.
    """

    fact: NDArray[np.uint8]
    limit: NDArray[np.float32]
    if_empty: NDArray[np.uint8]
    next: NDArray[np.int32]
    value: NDArray[np.float32]
    starts: NDArray[np.int32]
    counts: list[int]
    depth: int

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> "Trees":
        def numbers(name: str, kind: str) -> NDArray[Any]:
            return np.frombuffer(base64.b64decode(data[name]), dtype=kind)

        nodes = {name: numbers(name, kind) for name, kind in KINDS.items()}
        return cls(**nodes, starts=numbers("starts", "<i4"), counts=data["counts"],
                   depth=data["depth"])  # fmt: skip

    def scores(self, facts: NDArray[np.float32]) -> Numbers:
        """One score for each row and next status."""
        parts = [facts[at : at + ROWS_AT_ONCE] for at in range(0, len(facts), ROWS_AT_ONCE)]
        if len(parts) < 2:
            return self._some(facts)
        with ThreadPoolExecutor() as pool:
            return np.concatenate(list(pool.map(self._some, parts)))

    def _some(self, facts: NDArray[np.float32]) -> Numbers:
        size = len(facts)
        rows = np.arange(size)[:, None] * facts.shape[1]
        flat, empty = facts.ravel(), np.isnan(facts).ravel()
        node = np.broadcast_to(self.starts, (size, len(self.starts))).copy()
        for _ in range(self.depth):
            place = rows + self.fact[node]
            right = np.where(empty[place], self.if_empty[node] == 0, flat[place] > self.limit[node])
            following = self.next[node]
            # A node that ends a tree has a next node below zero.
            node = np.where(following < 0, node, following + right)
        values = self.value[node].astype(np.float64)
        result = np.zeros((size, STATUSES))
        at = 0
        for status, count in enumerate(self.counts):
            result[:, status] = values[:, at : at + count].sum(axis=1)
            at += count
        return result
