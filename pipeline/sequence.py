"""A small neural network that reads the last 12 months of each loan one by one.

It is only a challenger. It learns from the same rows as the model that comes with Rollcast and is
scored on the same moves, so the results page can say if reading the months one by one is worth it.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import torch
from numpy.typing import NDArray
from torch import Tensor, nn

from pipeline.learn import known_before, score
from pipeline.move_data import AHEAD, NOT_KNOWN
from pipeline.move_model import NAMES, STATUSES, table

HIDDEN = 48
WIDE = 128
ROUNDS = 3  # times that all rows are seen
AT_ONCE = 8192
FASTEST = 4e-3


class Network(nn.Module):
    """One part reads the months from old to new. The other part gets the facts of the loan."""

    def __init__(self, middle: Tensor, spread: Tensor) -> None:
        super().__init__()
        self.middle, self.spread = nn.Buffer(middle), nn.Buffer(spread)
        self.months = nn.GRU(4, HIDDEN, batch_first=True)
        self.rest = nn.Sequential(
            nn.Linear(HIDDEN + 2 * len(middle) + STATUSES, WIDE),
            nn.ReLU(),
            nn.Linear(WIDE, WIDE),
            nn.ReLU(),
            nn.Linear(WIDE, STATUSES),
        )

    def forward(self, facts: Tensor, status: Tensor, paid: Tensor) -> Tensor:
        months = torch.stack(
            [
                status.clamp(min=0) / 4,
                (status == NOT_KNOWN).float(),
                paid.clamp(min=0) / 10,
                (paid == NOT_KNOWN).float(),
            ],
            dim=2,
        ).flip(1)
        read = self.months(months)[0][:, -1]
        empty = torch.isnan(facts)
        usual = ((facts - self.middle) / self.spread).masked_fill(empty, 0).clamp(-6, 6)
        now = nn.functional.one_hot(facts[:, 0].long(), STATUSES).float()
        found: Tensor = self.rest(torch.cat([read, usual, empty.float(), now], dim=1))
        return found


def tensors(rows: pl.DataFrame) -> list[Tensor]:
    past = [rows[name].to_numpy().reshape(-1, AHEAD) for name in ("past_status", "past_paid")]
    return [torch.tensor(table(rows)), *(torch.tensor(values) for values in past)]


def train(rows: pl.DataFrame, rounds: int = ROUNDS, at_once: int = AT_ONCE) -> Network:
    torch.manual_seed(7)
    facts, status, paid = tensors(rows)
    after = torch.tensor(rows["next_status"].to_numpy()).long()
    weight = torch.tensor(rows["weight"].to_numpy())
    some = facts[torch.randperm(len(facts))[:200_000]].numpy()
    known = np.maximum(np.isfinite(some).sum(axis=0), 1)
    middle = np.nansum(some, axis=0) / known
    spread = np.sqrt(np.nansum((some - middle) ** 2, axis=0) / known) + 1e-3
    network = Network(torch.tensor(middle).float(), torch.tensor(spread).float())
    steps = max(1, rounds * (len(facts) // at_once + 1))
    learner = torch.optim.AdamW(network.parameters(), lr=FASTEST / 10)
    speed = torch.optim.lr_scheduler.OneCycleLR(learner, FASTEST, total_steps=steps)
    for _ in range(rounds):
        for part in torch.randperm(len(facts)).split(at_once):
            found = network(facts[part], status[part].float(), paid[part].float())
            each = nn.functional.cross_entropy(found, after[part], reduction="none")
            # Heavy rows stand for many quiet ones. The mean keeps the size of a step steady.
            loss = (each * weight[part]).sum() / weight[part].sum()
            learner.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(network.parameters(), 1.0)
            learner.step()
            speed.step()
    return network


def chances(network: Network, rows: pl.DataFrame) -> NDArray[np.float64]:
    with torch.no_grad():
        parts = [
            network(facts, status.float(), paid.float()).double().softmax(1).numpy()
            for facts, status, paid in zip(
                *(values.split(AT_ONCE) for values in tensors(rows)), strict=True
            )
        ]
    return np.concatenate(parts)


def test_year(rows: pl.DataFrame, year: int) -> dict[str, Any]:
    """Learn from what was known when the year began and score the moves of that year."""
    network = train(rows.filter(pl.col("moved_from") < known_before(year)))
    later = rows.filter(
        (pl.col("month") >= known_before(year)) & (pl.col("moved_from").dt.year() == year)
    )
    numbers = sum(values.numel() for values in network.parameters())
    return {
        "year": year,
        "tested_rows": later.height,
        "score_sequence": score(chances(network, later), later),
        "numbers_learned": numbers,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("work/learn"))
    parser.add_argument("--year", type=int, required=True)
    options = parser.parse_args()
    columns = [name for name in NAMES if name != "status_for_time"]
    more = ["month", "moved_from", "next_status", "weight", "past_status", "past_paid"]
    rows = pl.read_parquet(options.out / "rows" / "*.parquet", columns=[*columns, *more])
    result = test_year(rows, options.year)
    print(json.dumps(result, indent=1))
    folder = options.out / "models"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"sequence-{options.year}.json").write_text(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
