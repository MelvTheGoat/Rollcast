"""Write the results page and the summary file from the tests on past months.

Run: uv run python -m pipeline.results --data work/cars --tests work/learn/tests.parquet
"""

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.backtest import HORIZONS, errors, load_histories, on_the_same_windows
from pipeline.pool_history import TARGETS, History, month_date
from pipeline.track_record import ALL_SIZES, RANGE, SIZES, past_ratios, size_group

RELEASES = "https://github.com/MelvTheGoat/Rollcast/releases"
COMMAND = "uv run python -m pipeline.results --data work/cars --tests work/learn/tests.parquet"
PAGE = Path("docs/results.md")
SUMMARY = Path("track-record/backtest.json")
NAMES = {
    "model": "Rollcast model",
    "average_moves": "Average moves",
    "last_three_months": "Last three months",
    "loss_curve": "Loss curve",
}
TITLES = {"cash": "Cash collected", "defaults": "Defaults", "net_losses": "Net losses"}
SCORES = (
    (0, 620, "Below 620"),
    (620, 680, "620 to 679"),
    (680, 740, "680 to 739"),
    (740, 999, "740 and more"),
)
Table = list[list[str]]


def with_past_errors(rows: pl.DataFrame) -> pl.DataFrame:
    """Correct each forecast with the errors that were known at the time, and give its range.

    If a method was usually 5% too low, its next forecast is raised by 5%. Every method gets the
    same treatment.
    """
    made = pl.col("made")
    keys = ["method", "target", "horizon"]
    ends = ["low", "middle", "high"]
    parts = []
    by_year = rows.with_columns(year=made // 12).partition_by("year", as_dict=True)
    for (year,), mine in by_year.items():
        first = int(str(year)) * 12
        # A result is known two months after the last month of its window.
        ratios = past_ratios(rows.filter(made + pl.col("horizon") + 1 < first)).drop("windows")
        defaults = mine.filter(pl.col("target") == "defaults").select(
            "cik", "made", "method", "horizon", group=size_group(pl.col("forecast"))
        )
        every = ratios.filter(pl.col("group") == ALL_SIZES).drop("group")
        raw = pl.col("forecast")
        parts.append(
            mine.join(defaults, on=["cik", "made", "method", "horizon"], how="left")
            .join(ratios, on=[*keys, "group"], how="left")
            .join(every, on=keys, how="left", suffix="_all")
            .with_columns(pl.coalesce(name, f"{name}_all").alias(name) for name in ends)
            .with_columns(
                raw=raw,
                forecast=raw * pl.col("middle").fill_null(1.0),
                low=raw * pl.col("low"),
                high=raw * pl.col("high"),
            )
            .drop("group", "middle", *(f"{name}_all" for name in ends))
        )
    return pl.concat(parts)


def coverage(ranges: pl.DataFrame, *by: str) -> pl.DataFrame:
    """The share of results inside the range, in percent."""
    known = ranges.filter(pl.col("low").is_not_null())
    inside = pl.col("actual").is_between("low", "high")
    keys = ["method", "target", "horizon", *by]
    return (
        known.group_by(keys)
        .agg((100 * inside.mean()).alias("inside"), pl.len().alias("windows"))
        .sort(keys)
    )


def pick_best(rows: pl.DataFrame) -> dict[str, str]:
    """For each target, the method with the smallest error, with every horizon counting the same."""
    found = errors(rows).group_by("target", "method").agg(pl.col("error_percent").mean())
    best = found.sort("error_percent", "method").group_by("target", maintain_order=True).first()
    return {target: method for target, method, _ in best.sort("target").iter_rows()}


def markdown(header: list[str], rows: Table) -> str:
    lines = [header, ["---"] + ["---:"] * (len(header) - 1), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def _percent(value: float | None) -> str:
    return "" if value is None else f"{value:.1f}%"


def _inside(method: str) -> str:
    """The name of a method, for the middle of a line."""
    return NAMES[method] if method == "model" else NAMES[method].lower()


def _bold_if_best(values: dict[str, float], method: str) -> str:
    text = _percent(values.get(method))
    return f"**{text}**" if text and values[method] == min(values.values()) else text


def _millions(value: float) -> str:
    return f"{value / 1e6:,.1f}"


def main_table(found: pl.DataFrame, target: str, methods: list[str]) -> str:
    """Errors at each horizon. The smallest one is in bold."""
    rows = []
    mine = found.filter(pl.col("target") == target)
    for method in methods:
        line = [NAMES[method]]
        for horizon in HORIZONS:
            here = mine.filter(pl.col("horizon") == horizon)
            value = here.filter(pl.col("method") == method)["error_percent"].item()
            text = _percent(value)
            line.append(f"**{text}**" if value == here["error_percent"].min() else text)
        year = mine.filter((pl.col("method") == method) & (pl.col("horizon") == 12))
        unit = _millions if target != "defaults" else lambda v: f"{v:,.0f}"
        line += [
            unit(year["error"].item() / year["windows"].item()),
            f"{year['bias_percent'].item():+.1f}%",
        ]
        rows.append(line)
    amount = "loans" if target == "defaults" else "USD million"
    return markdown(
        [
            "Method",
            "1 month",
            "3 months",
            "6 months",
            "12 months",
            f"Average error of a forecast at 12 months, {amount}",
            "Too high or low at 12 months",
        ],
        rows,
    )


def split_table(
    rows: pl.DataFrame,
    by: str,
    title: str,
    methods: list[str],
    horizon: int,
    label: Callable[[Any], str],
) -> str:
    """Errors for groups of windows, such as years or lenders, at one horizon."""
    found = errors(
        rows.filter((pl.col("horizon") == horizon) & pl.col("method").is_in(methods)), by
    )
    lines = []
    for group in found[by].drop_nulls().unique().sort().to_list():
        here = found.filter(pl.col(by) == group)
        line = [label(group), str(here["pools"].to_list()[0])]
        for target in TARGETS:
            mine = here.filter(pl.col("target") == target)
            values = dict(mine.select("method", "error_percent").iter_rows())
            line += [_bold_if_best(values, method) for method in methods]
        lines.append(line)
    heads = [f"{TITLES[target]}, {_inside(m)}" for target in TARGETS for m in methods]
    return markdown([title, "Pools", *heads], lines)


def provision_gain(
    rows: pl.DataFrame, balances: pl.DataFrame, best: str, simple: str
) -> dict[str, float]:
    """How much closer the forecast of 12 months of losses was, for each 100 million of loans."""
    year = rows.filter((pl.col("target") == "net_losses") & (pl.col("horizon") == 12))
    joined = year.join(balances, on=["cik", "made"])
    gap = (pl.col("forecast") - pl.col("actual")).abs().sum() / pl.col("balance").sum() * 1e8
    found = dict(joined.group_by("method").agg(gap.alias("gap")).iter_rows())
    return {"best": found[best], "simple": found[simple]}


def balances_when_made(histories: list[History], rows: pl.DataFrame) -> pl.DataFrame:
    """The balance of each pool in the newest file that was known."""
    whole = {history.cik: history for history in histories}
    keys = rows.select("cik", "made").unique().sort("cik", "made")
    values = []
    for cik, made in keys.iter_rows():
        history = whole[cik]
        values.append(float(history.balance[made - 2 - history.first].sum()))
    return keys.with_columns(balance=pl.Series(values, dtype=pl.Float64)).filter(
        pl.col("balance") > 0
    )


def write(data: Path, tests: Path, scores: Path | None, models: Path | None) -> None:
    rows = with_past_errors(on_the_same_windows(pl.read_parquet(tests)))
    histories = load_histories(data)
    lenders = pl.DataFrame(
        [(h.cik, h.lender) for h in histories], schema=["cik", "lender"], orient="row"
    ).with_columns(pl.col("cik").cast(rows.schema["cik"]))
    rows = rows.join(lenders, on="cik")
    order = [name for name in NAMES if name in rows["method"].unique().to_list()]
    best = pick_best(rows)
    found = errors(rows)
    simple = "average_moves"
    mine = "model" if "model" in order else best["net_losses"]
    shown = [mine, simple] if mine != simple else [simple, "last_three_months"]
    inside = coverage(rows)
    raw = errors(rows.with_columns(forecast=pl.col("raw")))
    gain = provision_gain(rows, balances_when_made(histories, rows), mine, simple)
    pools, windows = rows["cik"].n_unique(), rows.select("cik", "made").unique().height
    months = rows["made"].to_list()
    first, last = month_date(min(months)), month_date(max(months))
    parts = [
        "# Results",
        "This page is written by a script. Do not edit it by hand. The command is at the end.",
        "## What was tested",
        f"We made {windows:,} forecasts for {pools} US car loan pools, for months from "
        f"{first:%B %Y} "
        f"to {last:%B %Y}. Each forecast used only files that were public on that day. "
        "Then we compared it with what the lender reported later.",
        "The error is the sum of all gaps between forecast and result, for each 100 of the real "
        "total. A gap counts in full, whether the forecast was too high or too low. Smaller is "
        "better. The best method is in bold. [How the simple methods "
        "work](models.md#simple-methods).",
        "If a method was usually too low or too high in the past, its forecast is corrected by "
        "that share. Only results that were known at the time are used, and every method gets this "
        "correction. The numbers without it are further down.",
        "## Errors",
    ]
    for target in TARGETS:
        parts += [f"### {TITLES[target]}", main_table(found, target, order)]
    parts += ["## In money", _money_text(gain, mine, simple)]
    parts += [
        "## Does the range hold the result?",
        f"Each forecast has a range that should hold the result {RANGE:.0%} of the time. The range "
        "comes from the size of past errors that were known when the forecast was made. This is "
        "the "
        "share of results that really fell inside.",
        _coverage_table(inside, best),
        "## Without the correction",
        "The same errors, if past errors are not used to correct the forecasts.",
        *(f"**{TITLES[target]}**\n\n{main_table(raw, target, order)}" for target in TARGETS),
        "## By year",
        "Six months ahead. The year is the one in which the forecast was made.",
        split_table(rows, "year", "Year", shown, 6, lambda y: str(y)),
        "## By lender",
        "Six months ahead.",
        split_table(rows, "lender", "Lender", shown, 6, str),
    ]
    if scores and scores.exists():
        parts += _score_part(rows, scores, shown)
    if models:
        parts += _split_part(models)
    parts += [
        "## How to repeat this",
        f"The data and the tests are files in the [releases]({RELEASES}) of this repo. "
        "The tests run in the workflow [`learn.yml`](../.github/workflows/learn.yml).",
        f"```bash\n{COMMAND}\n```",
    ]
    PAGE.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    summary = {
        "best": best,
        "pools": pools,
        "forecasts": windows,
        "first_month": f"{first:%Y-%m}",
        "last_month": f"{last:%Y-%m}",
        "error_percent": [
            {k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()}
            for row in found.select(
                "target", "horizon", "method", "windows", "error_percent", "bias_percent"
            ).to_dicts()
        ],
        "inside_range_percent": [
            {**row, "inside": round(row["inside"], 1)}
            for row in inside.filter(
                pl.any_horizontal(
                    (pl.col("target") == t) & (pl.col("method") == m) for t, m in best.items()
                )
            ).to_dicts()
        ],
        "size_groups": {"defaults_expected": list(SIZES)},
    }
    SUMMARY.parent.mkdir(exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")


def _money_text(gain: dict[str, float], mine: str, simple: str) -> str:
    closer = gain["simple"] - gain["best"]
    word = "closer to" if closer >= 0 else "further from"
    return (
        "The money that fails and does not come back in the next 12 months is the core of a "
        f"provision. For each 100 million USD of loans, the forecast from the {_inside(mine)} "
        f"method was {gain['best']:,.0f} USD away from the real loss on average. With the "
        f"{_inside(simple)} method it was {gain['simple']:,.0f} USD away. So the first one was "
        f"{abs(closer):,.0f} USD {word} the real loss."
    )


def _coverage_table(inside: pl.DataFrame, best: dict[str, str]) -> str:
    rows = []
    for target in TARGETS:
        mine = inside.filter((pl.col("target") == target) & (pl.col("method") == best[target]))
        values = dict(mine.select("horizon", "inside").iter_rows())
        rows.append(
            [
                f"{TITLES[target]}, {_inside(best[target])}",
                *(_percent(values.get(h)) for h in HORIZONS),
            ]
        )
    return markdown(["Forecast", "1 month", "3 months", "6 months", "12 months"], rows)


def _score_part(rows: pl.DataFrame, path: Path, shown: list[str]) -> list[str]:
    middle = pl.read_parquet(path).select("cik", "middle_score").unique().drop_nulls()
    joined = rows.join(middle.with_columns(pl.col("cik").cast(rows.schema["cik"])), on="cik")
    place = pl.sum_horizontal(pl.col("middle_score") >= low for low, _, _ in SCORES) - 1
    return [
        "## By credit score",
        "Six months ahead. A pool is placed by the credit score of its middle loan at the start.",
        split_table(
            joined.with_columns(band=place),
            "band",
            "Middle score",
            shown,
            6,
            lambda b: SCORES[b][2],
        ),
    ]


def _split_part(models: Path) -> list[str]:
    entries = [json.loads(path.read_text()) for path in sorted(models.glob("moves-*.json"))]
    entries = [entry for entry in entries if "score_split" in entry]
    if not entries:
        return []
    rows = [
        [
            str(e["year"]),
            *(f"{e[name]:.4f}" for name in ("score_table_of_moves", "score_split", "score_free")),
        ]
        for e in entries
    ]
    lost = [100 * (e["score_split"] / e["score_free"] - 1) for e in entries]
    return [
        "## What the split design costs",
        "The model is split into a loan part and a time part, so that it can run in a browser. "
        "This table compares single moves of loans in years the model never saw. The number is "
        "the log "
        "loss, a measure of how far the chances were from what happened. Smaller is better.",
        markdown(["Year", "Same chance for all", "Split model", "Without the split"], rows),
        f"On average, the split makes the score {sum(lost) / len(lost):.1f}% "
        + ("worse." if sum(lost) > 0 else "better, or no worse."),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    parser.add_argument("--tests", type=Path, default=Path("work/learn/tests.parquet"))
    parser.add_argument("--scores", type=Path)
    parser.add_argument("--models", type=Path)
    options = parser.parse_args()
    write(options.data, options.tests, options.scores, options.models)
    return 0


if __name__ == "__main__":
    sys.exit(main())
