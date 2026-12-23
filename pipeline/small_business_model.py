"""Learn from SBA loans how the chance of default changes with loan age and the economy.

The SBA files show how each loan ended, but not whether it was late before that. So this gives two
things: the chance of a charge-off in each month of a loan's life, and how much that chance rises
with unemployment. The steps from on time to very late come from the car loans.

Run: uv run python -m pipeline.small_business_model
"""

import argparse
import datetime as dt
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from pipeline.ship_model import Leaf, Split, Tree, pack, write_model
from rollcast.moves import DEFAULT, OPEN, PAID_OFF, planned_payments
from rollcast.settings import default_settings
from rollcast.trees import STATUSES

Floats = NDArray[np.float64]
# Groups of loan age and months left. The last group has no end.
AGES = (0, 3, 6, 9, 12, 18, 24, 30, 36, 48, 60, 72, 84, 120)
LEFT = (0, 24, 60, 84, 120, 240)
USUAL_AGE = AGES.index(36)  # for loans without a start date
USUAL_LEFT = LEFT.index(24)
WORDS = ["business", "businesses", "commercial", "company", "merchant", "sba", "sme", "smes"]
QUARTERS = 80  # of loan age. Older loans are left out
# Charge-offs were booked late in 2004 and caught up in 2005 and 2006.
BOOKED_LATE = (2004, 2005, 2006)
# The state paid many borrowers' instalments in these years.
HELPED = (2020, 2021, 2022)
FIRST_YEAR = 1998


@dataclass(frozen=True)
class Effect:
    """How much charge-offs rise with one more point of unemployment, in logs."""

    slope: float
    quarters: int
    charge_offs: int


def quarter(name: str) -> pl.Expr:
    return pl.col(name).dt.year() * 4 + pl.col(name).dt.quarter().cast(pl.Int32) - 1


def lives(loans: pl.DataFrame, last: dt.date) -> pl.DataFrame:
    """For each loan that was paid out: first quarter, months lived, term and if it failed.

    About one in ten payoffs has no month, nearly all of loans from before 2002. They get a
    random life from loans with a similar term that were paid off, and whose month is known.
    """
    started = loans.filter(pl.col("outcome").is_in(["paid", "charged_off", "open"])).with_columns(
        start=pl.coalesce("start", "approved"),
        failed=pl.col("outcome") == "charged_off",
        paid=pl.col("outcome") == "paid",
    )
    end = (
        pl.when("failed")
        .then("charge_off_month")
        .when(pl.col("outcome") == "paid")
        .then("paid_month")
        .otherwise(last)
    )
    months = (end.dt.year() - pl.col("start").dt.year()) * 12
    months = months + end.dt.month().cast(pl.Int32) - pl.col("start").dt.month().cast(pl.Int32)
    started = started.with_columns(months=months, long=pl.col("term") // 24)
    random = np.random.default_rng(1)
    parts = []
    for part in started.partition_by("long", maintain_order=True):
        paid = part["outcome"] == "paid"
        known = part.filter(paid & part["months"].is_not_null())["months"].to_numpy()
        missing = paid & part["months"].is_null()
        if missing.any() and len(known):
            drawn = pl.Series(random.choice(known, part.height), dtype=pl.Int32)
            filled = pl.when(missing).then(drawn).otherwise("months").alias("months")
            part = part.with_columns(filled)
        parts.append(part)
    return (
        pl.concat(parts)
        .filter((pl.col("months") >= 0) & (pl.col("term") > 0))
        .select("start", "months", "term", "failed", "paid")
    )


def by_age(loans: pl.DataFrame, last: dt.date) -> pl.DataFrame:
    """Loans at risk and charge-offs, by start quarter, term and quarter of age."""
    counts = (
        loans.with_columns(
            begin=quarter("start"),
            age=(pl.col("months") // 3).clip(0, QUARTERS).cast(pl.Int32),
            term=(pl.col("term") / 12).ceil().cast(pl.Int32),
        )
        .group_by("begin", "term", "age")
        .agg(pl.len().alias("ended"), pl.col("failed", "paid").sum())
    )
    ages = pl.DataFrame({"age": range(QUARTERS)}, schema={"age": pl.Int32()})
    grid = counts.select("begin", "term").unique().join(ages, how="cross")
    # Everyone who ended at this age or later was at risk.
    grid = pl.concat(
        [grid, counts.filter(pl.col("age") == QUARTERS).select("begin", "term", "age")]
    )
    rows = grid.join(counts, on=["begin", "term", "age"], how="left").fill_null(0)
    rows = rows.sort("begin", "term", "age").with_columns(
        risk=pl.col("ended").cum_sum(reverse=True).over("begin", "term"),
        now=pl.col("begin") + pl.col("age"),
    )
    whole = last.year * 4 + (last.month - 1) // 3
    return rows.filter((pl.col("age") < QUARTERS) & (pl.col("risk") > 0) & (pl.col("now") < whole))


def unemployment_effect(rows: pl.DataFrame, unemployment: pl.DataFrame) -> Effect:
    """Fit charge-offs by age, term and unemployment in the same quarter (Poisson regression)."""
    level = unemployment.group_by(quarter("month").alias("now")).agg(pl.col("value").mean())
    year = pl.col("now") // 4
    used = rows.join(level, on="now").filter(
        (year >= FIRST_YEAR) & ~year.is_in([*BOOKED_LATE, *HELPED])
    )
    groups = pl.struct(pl.col("term").clip(1, 25), pl.col("age").clip(0, 40) // 2)
    group = used.select(groups.rank("dense").alias("g"))["g"].to_numpy() - 1
    x = used["value"].to_numpy() - 5.5
    failed, risk = used["failed"].to_numpy().astype(float), used["risk"].to_numpy().astype(float)
    size, slope = int(group.max()) + 1, 0.0

    def add_up(values: Floats) -> Floats:
        return np.asarray(np.bincount(group, values, size))

    for _ in range(50):
        plain = risk * np.exp(slope * x)
        expected = (add_up(failed) / np.maximum(add_up(plain), 1e-12))[group] * plain
        middle = (add_up(expected * x) / np.maximum(add_up(expected), 1e-12))[group]
        step = float(((failed - expected) * x).sum() / (expected * (x - middle) ** 2).sum())
        slope += step
        if abs(step) < 1e-9:
            break
    return Effect(slope, used["now"].n_unique(), int(failed.sum()))


def usual_economy(rows: pl.DataFrame, unemployment: pl.DataFrame, slope: float) -> pl.DataFrame:
    """Loans at risk, scaled so that charge-offs look as they would at average unemployment."""
    level = unemployment.group_by(quarter("month").alias("now")).agg(pl.col("value").mean())
    used = rows.join(level, on="now").filter(~(pl.col("now") // 4).is_in(list(HELPED)))
    middle = np.average(used["value"].to_numpy(), weights=used["risk"].to_numpy())
    return used.with_columns(risk=pl.col("risk") * ((pl.col("value") - middle) * slope).exp())


def monthly_table(rows: pl.DataFrame, event: str) -> Floats:
    """The chance to fail or to be paid off in one month, by group of age and of months left.

    It is a factor for the age times a factor for the months left. Loan programs come and go, so
    single cells would show the program and not the age. Loans past their end date are left out,
    because those that are still open then have mostly failed already.
    """
    months = pl.col("age") * 3 + 1  # the middle month of the quarter
    left = pl.col("term") * 12 - months
    placed = rows.filter(left > 0).with_columns(
        a=pl.sum_horizontal(months >= start for start in AGES) - 1,
        b=pl.sum_horizontal(left >= start for start in LEFT) - 1,
    )
    failed, risk = np.zeros((len(AGES), len(LEFT))), np.zeros((len(AGES), len(LEFT)))
    sums = placed.group_by("a", "b").agg(pl.col(event, "risk").sum())
    for a, b, bad, at_risk in sums.iter_rows():
        failed[a, b], risk[a, b] = bad, at_risk
    by_left = np.ones(len(LEFT))
    for _ in range(200):
        by_age = failed.sum(axis=1) / np.maximum((risk * by_left).sum(axis=1), 1e-9)
        by_left = failed.sum(axis=0) / np.maximum((risk * by_age[:, None]).sum(axis=0), 1e-9)
    return np.asarray(np.outer(by_age, by_left) / 3)


def add_to_scores(moves: Floats, failing: float, paying: float) -> tuple[float, float]:
    """What to add to the scores of getting worse and of paying off, to reach the wanted chances.

    `moves` is the usual table of moves. The chances are for a whole group of open loans, some on
    time and some late, after the mix of the two has settled.
    """
    behind = np.triu(np.ones((OPEN, STATUSES)), 1)
    behind[:, PAID_OFF] = 0
    worse = pays = 0.0
    for _ in range(500):
        chance = moves * np.exp(worse * behind)
        chance[:, PAID_OFF] *= np.exp(pays)
        chance /= chance.sum(axis=1, keepdims=True)
        place = np.full(OPEN, 1 / OPEN)
        for _ in range(60):
            place = place @ chance[:, :OPEN]
            place /= place.sum()
        fails, paid = place @ chance[:, DEFAULT], place @ chance[:, PAID_OFF]
        worse += 0.3 * np.log(failing / fails)
        pays += 0.7 * np.log(paying / paid)
        if abs(np.log(failing / fails)) + abs(np.log(paying / paid)) < 1e-6:
            break
    return float(worse), float(pays)


def _between(fact: str, starts: tuple[int, ...], parts: list[Tree], usual: int) -> Tree:
    """Pick one of the parts by a fact. Without the fact, use the part that is given as usual."""
    if len(parts) == 1:
        return parts[0]
    half = len(parts) // 2
    return Split(
        fact,
        starts[half] - 0.5,
        usual < half,
        _between(fact, starts[:half], parts[:half], usual),
        _between(fact, starts[half:], parts[half:], usual - half),
    )


def as_trees(moves: Floats, failing: Floats, paying: Floats) -> dict[str, Any]:
    """The model as trees, so that both engines can read it like any other model."""
    added = [
        [add_to_scores(moves, *pair) for pair in zip(*rows, strict=True)]
        for rows in zip(failing, paying, strict=True)
    ]
    statuses = tuple(range(OPEN))

    def by_time(which: int) -> Tree:
        rows: list[Tree] = [
            _between("months_left", LEFT, [Leaf(cell[which]) for cell in row], USUAL_LEFT)
            for row in added
        ]
        return _between("age", AGES, rows, USUAL_AGE)

    by_status: list[list[Tree]] = []
    for after in range(STATUSES):
        logs: list[Tree] = [Leaf(float(np.log(max(row[after], 1e-7)))) for row in moves]
        trees = [_between("status_for_time", statuses, logs, 0)]
        if after == PAID_OFF:
            trees.append(by_time(1))
        elif after > 0:
            # Only a status that is worse than the one before counts as getting worse.
            time = by_time(0)
            each: list[Tree] = [time if before < after else Leaf(0.0) for before in statuses]
            trees.append(_between("status_for_time", statuses, each, 0))
        by_status.append(trees)
    return pack(["status_for_time", "age", "months_left"], by_status)


def usual_moves(data: Path) -> Floats:
    """The average table of moves of the car loan pools. Every pool counts the same."""
    moves = pl.read_parquet(data / "moves.parquet").filter(pl.col("before") < OPEN)
    counts = moves.group_by("cik", "before", "status").agg(pl.col("loans").sum())
    share = pl.col("loans") / pl.col("loans").sum().over("cik", "before")
    table = np.zeros((OPEN, STATUSES))
    for before, after, value in (
        counts.with_columns(share=share).group_by("before", "status").agg(pl.col("share").sum())
    ).iter_rows():
        table[before, after] = value
    # A loan cannot skip a late group in one month. Such moves are mistakes in the files.
    table[:, :OPEN] = np.tril(table[:, :OPEN], 1)
    return np.asarray(table / table.sum(axis=1, keepdims=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("work/sba"))
    parser.add_argument("--cars", type=Path, default=Path("work/cars"))
    parser.add_argument("--out", type=Path, default=Path("work/sba/found.json"))
    parser.add_argument(
        "--model", type=Path, default=Path("src/rollcast/models/small_business.json")
    )
    options = parser.parse_args()
    about = json.loads((options.data / "about.json").read_text())
    last = dt.date.fromisoformat(about["as_of"]).replace(day=1)
    economy = pl.read_parquet(options.data / "economy.parquet")
    series = economy.filter(pl.col("series") == "unemployment").sort("month", "known")
    unemployment = series.group_by("month").last()
    loans = lives(pl.read_parquet(options.data / "loans.parquet"), last)
    rows = by_age(loans, last)
    effect = unemployment_effect(rows, unemployment)
    calm = usual_economy(rows, unemployment, effect.slope)
    failing, paying = (monthly_table(calm, event) for event in ("failed", "paid"))
    found = {
        "as_of": about["as_of"],
        "loans": loans.height,
        "unemployment_effect": round(effect.slope, 4),
        "quarters": effect.quarters,
        "charge_offs": effect.charge_offs,
        "ages": AGES,
        "months_left": LEFT,
        "monthly_chance": [[round(float(value), 6) for value in row] for row in failing],
    }
    options.out.write_text(json.dumps(found, indent=1) + "\n")
    print(json.dumps({k: v for k, v in found.items() if k != "monthly_chance"}))
    for age, row in zip(AGES, failing, strict=True):
        print(f"{age:4} months:", *(f"{12 * value:7.2%}" for value in row))
    write_model(
        options.model,
        {
            "name": "small business loans",
            "learned_from": "US small business loans backed by the SBA",
            "trained_to": f"{last:%Y-%m}",
            "words": WORDS,
            "payments": planned_payments(default_settings("month")).round(5).tolist(),
            "recovery": [],
            "loan": pack([], [[Leaf(0.0)] for _ in range(STATUSES)]),
            "time": as_trees(usual_moves(options.cars), failing, paying),
        },
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
