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
from pipeline.ranges import CORRECTS_ITSELF, RANGE, SIZES, with_past_errors
from rollcast import spec
from rollcast.ranges import normal_limit, usual_error

RELEASES = "https://github.com/MelvTheGoat/Rollcast/releases"
COMMAND = """uv run python -m pipeline.results --data work/cars --tests work/model/tests.parquet \\
  --scores work/model/payments.parquet --models work/model"""
# Groups of months ahead, with the month whose usual error is shown.
STEPS = {"1": 1, "2 to 3": 3, "4 to 5": 5, "6 to 12": 12}
PAGE = Path("docs/results.md")
MEASURED = Path("docs/measured")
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
    # The model is compared with the simple method that does best.
    simple = pick_best(rows.filter(pl.col("method") != "model"))["net_losses"]
    mine = "model" if "model" in order else best["net_losses"]
    shown = [mine, simple] if mine != simple else [simple, "average_moves"]
    inside = coverage(rows)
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
        "If a simple method was usually too low or too high in the past, its forecast is "
        "corrected by that share. Only results that were known at the time are used. The Rollcast "
        "model does not get this correction, because it already learns from the last months of "
        "each pool. [Further down](#the-correction) are the numbers the other way around.",
        "## Errors",
    ]
    for target in TARGETS:
        parts += [f"### {TITLES[target]}", main_table(found, target, order)]
    parts += ["## In money", _money_text(gain, mine, simple)]
    parts += [
        "## Does the range hold the result?",
        f"Each forecast has a range that should hold the result {RANGE:.0%} of the time. The range "
        "comes from the size of past errors that were known when the forecast was made. If older "
        "ranges held too few results, the new ones are made wider. This is the share of results "
        "that really fell inside.",
        _coverage_table(inside, best),
        "The same by year in which the forecast was made, 12 months ahead:",
        _coverage_by_year(coverage(rows, "year"), best),
        "A range from past errors cannot know about a kind of year that has never happened. In "
        "2020 and 2021 there were only a few years of filings to learn from, and then came the "
        "pandemic, help from the state and high car prices.",
        "## The correction",
        "The errors with and without the correction from past errors, for every method. The "
        "numbers that count above are marked with a star.",
        *(
            f"**{TITLES[target]}**\n\n{_correction_table(rows, target, order)}"
            for target in TARGETS
        ),
        "## By year",
        "Six months ahead. The year is the one in which the forecast was made.",
        split_table(rows, "year", "Year", shown, 6, lambda y: str(y)),
        "## By lender",
        "Six months ahead.",
        split_table(rows, "lender", "Lender", shown, 6, str),
    ]
    if scores and scores.exists():
        parts += _score_part(rows, scores, shown)
    if mine == "model":
        parts += _worse_part(rows, mine, simple, scores)
    if models:
        parts += _split_part(models)
        if (models.parent / "small.parquet").exists():
            parts += _small_part(models.parent / "small.parquet")
        elif (models / "small.parquet").exists():
            parts += _small_part(models / "small.parquet")
    parts += _speed_part(MEASURED)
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


def _correction_table(rows: pl.DataFrame, target: str, methods: list[str]) -> str:
    mine = rows.filter(pl.col("target") == target)
    lines = []
    for column, words in (("raw", "without"), ("with_correction", "with")):
        found = errors(mine.with_columns(forecast=pl.col(column)))
        for method in methods:
            here = dict(
                found.filter(pl.col("method") == method)
                .select("horizon", "error_percent")
                .iter_rows()
            )
            counts = (method == CORRECTS_ITSELF) == (column == "raw")
            star = "\\*" if counts else ""
            lines.append(
                [f"{NAMES[method]}, {words}{star}", *(_percent(here.get(h)) for h in HORIZONS)]
            )
    return markdown(["Method", "1 month", "3 months", "6 months", "12 months"], sorted(lines))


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


def _coverage_by_year(inside: pl.DataFrame, best: dict[str, str]) -> str:
    year = inside.filter(pl.col("horizon") == HORIZONS[-1])
    years = year["year"].unique().sort().to_list()
    rows = []
    for target in TARGETS:
        mine = year.filter((pl.col("target") == target) & (pl.col("method") == best[target]))
        values = dict(mine.select("year", "inside").iter_rows())
        rows.append([TITLES[target], *(_percent(values.get(y)) for y in years)])
    return markdown(["Forecast", *map(str, years)], rows)


def _score_part(rows: pl.DataFrame, path: Path, shown: list[str]) -> list[str]:
    joined, place = _with_score(rows, path)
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


def _worse_part(rows: pl.DataFrame, mine: str, simple: str, middle: Path | None) -> list[str]:
    """Every year, lender and score group in which the simple method was better."""
    shown = rows.filter(pl.col("horizon") == 6, pl.col("method").is_in([mine, simple]))
    groups: list[tuple[str, pl.DataFrame]] = [
        ("Year ", shown.with_columns(name=pl.col("year").cast(pl.String))),
        ("", shown.with_columns(name=pl.col("lender"))),
    ]
    if middle and middle.exists():
        joined, place = _with_score(shown, middle)
        named = place.cast(pl.Int64).replace_strict(dict(enumerate(s[2] for s in SCORES)))
        groups.append(("Credit score ", joined.with_columns(name=named)))
    lines = []
    for kind, table in groups:
        wide = errors(table, "name").pivot(
            on="method", index=["target", "name", "pools"], values="error_percent"
        )
        lines += [
            [
                f"{kind}{row['name']}",
                TITLES[row["target"]],
                str(row["pools"]),
                _percent(row[mine]),
                _percent(row[simple]),
            ]
            for row in wide.filter(pl.col(mine) > pl.col(simple)).sort("name", "target").to_dicts()
        ]
    text = (
        "Every year, lender and credit score group in which the simple method had a smaller "
        "error, six months ahead. Groups with few pools can differ by luck."
    )
    if not lines:
        return ["## Where the model does worse", "In no year, lender or credit score group."]
    head = ["Group", "Number", "Pools", NAMES[mine], NAMES[simple]]
    return ["## Where the model does worse", text, markdown(head, lines)]


def _with_score(rows: pl.DataFrame, path: Path) -> tuple[pl.DataFrame, pl.Expr]:
    """The pools with the credit score of their middle loan, and the place of its group."""
    middle = pl.read_parquet(path).select("cik", "middle_score").unique().drop_nulls()
    place = pl.sum_horizontal(pl.col("middle_score") >= low for low, _, _ in SCORES) - 1
    return rows.join(middle.with_columns(pl.col("cik").cast(rows.schema["cik"])), on="cik"), place


def _split_part(models: Path) -> list[str]:
    """The model against other kinds of models, and by group of borrowers."""
    entries = [json.loads(path.read_text()) for path in sorted(models.glob("moves-*.json"))]
    entries = [entry for entry in entries if "score_split" in entry]
    if not entries:
        return []
    for entry in entries:
        network = models / f"sequence-{entry['year']}.json"
        if network.exists():
            entry |= json.loads(network.read_text())
    names = {
        "score_table_of_moves": "Same chance for all",
        "score_split": "Our model",
        "score_free": "Without the split",
        "score_sequence": "Neural network",
    }
    names = {key: name for key, name in names.items() if all(key in e for e in entries)}
    rows = [[str(e["year"]), *(f"{e[name]:.4f}" for name in names)] for e in entries]

    def better(name: str) -> float:
        return sum(100 * (1 - e[name] / e["score_split"]) for e in entries) / len(entries)

    parts = [
        "## Other kinds of models",
        "Our model is split into a loan part and a time part, so that it can run in a browser and "
        "give reasons. This table compares it with others on single moves of loans, in years the "
        "models never saw. The number is the log loss, a measure of how far the chances were from "
        "what happened. Smaller is better.",
        markdown(["Year", *names.values()], rows),
        f"On average, the model without the split is {better('score_free'):.1f}% better than ours.",
    ]
    if "score_sequence" in names:
        parts[-1] += (
            f" The neural network, which reads the last 12 months of each loan, is "
            f"{better('score_sequence'):.1f}% better. We [do not use "
            "it](decisions/0019-no-neural-network.md)."
        )
    return parts + _group_part(entries)


def _group_part(entries: list[dict[str, Any]]) -> list[str]:
    known = [entry for entry in entries if entry.get("groups")]
    if not known:
        return []
    names = [group["group"] for group in known[-1]["groups"]]
    lines = []
    for place, name in enumerate(names):
        ratios = [
            e["groups"][place]["expected"] / max(e["groups"][place]["real"], 1e-9) for e in known
        ]
        lines.append([name[0].upper() + name[1:], *(f"{ratio:.2f}" for ratio in ratios)])
    return [
        "## Is it equally right for each group of borrowers?",
        "Expected defaults in the next month for each real one, in years the model never saw. "
        "Above 1 means that the model expected too many. A group should be close to the line for "
        "all loans. If not, its borrowers look riskier, or safer, than they are. This is before "
        "the model corrects itself with the last months of each pool.",
        markdown(["Group", *(str(entry["year"]) for entry in known)], lines),
    ]


def _month_group() -> pl.Expr:
    group = pl.lit(None, pl.String)
    for name, last in reversed(STEPS.items()):
        group = pl.when(pl.col("step") <= last).then(pl.lit(name)).otherwise(group)
    return group


def usual_errors(rows: pl.DataFrame) -> pl.DataFrame:
    """The usual error, as a share, that makes the ranges hold as much as they should.

    The largest books show it best, because luck with single loans matters least there.
    """
    limit = normal_limit(RANGE)
    miss = pl.col("actual") - pl.col("forecast")
    months = pl.when(miss > 0).then("months_high").otherwise("months_low")
    left = miss**2 - months**2 - (limit * pl.col("luck")) ** 2
    needed = left.clip(0).sqrt() / pl.col("level")
    return (
        rows.filter(pl.col("size") == pl.col("size").max(), pl.col("level") > 0)
        .group_by("target", _month_group().alias("months"))
        .agg((100 * needed.quantile(RANGE)).alias("needed"))
    )


def _usual_part(rows: pl.DataFrame, titles: dict[str, str]) -> list[str]:
    found = {(row[0], row[1]): row[2] for row in usual_errors(rows).iter_rows()}
    table = [
        [months, *(f"{found[target, months]:.1f}% ({_used(target, step)})" for target in titles)]
        for months, step in STEPS.items()
    ]
    return [
        "A part of each range is the usual error of such forecasts, as a share of the forecast. "
        "This is the share that would make the ranges of the largest books hold exactly "
        f"{RANGE:.0%}. The share that the tool uses is in brackets.",
        markdown(["Month", *titles.values()], table),
    ]


def _used(target: str, step: int) -> str:
    return f"{100 * usual_error(target, step - 1, 12.0):.1f}%"


def _small_part(path: Path) -> list[str]:
    """The lender tool on small samples of the pools."""
    rows = pl.read_parquet(path)
    used = f"model_{spec.load('engine')['built_in_weight']}"
    names = {used: "with model", "no_model": "without", "same_rates": "same as before"}
    keys = ["size", "history", "target", "method"]
    year = rows.group_by("cik", "month", *keys).agg(pl.col("forecast", "actual").sum())
    gap = (pl.col("forecast") - pl.col("actual")).abs().sum()
    found = year.group_by(keys).agg(
        (100 * gap / pl.col("actual").sum()).alias("error"), pl.len().alias("books")
    )
    values = {tuple(row[:4]): row[4] for row in found.iter_rows()}
    books = {tuple(row[:2]): row[5] for row in found.iter_rows()}
    targets = {"cash": "Cash", "defaults": "Defaults", "net_loss": "Net losses"}
    lines = []
    for size, history in sorted(books):
        line = [f"{size:,}", str(history), str(books[size, history])]
        for target in targets:
            mine = {name: values[size, history, target, name] for name in names}
            line += [_bold_if_best(mine, name) for name in names]
        lines.append(line)
    heads = [f"{title}, {name}" for title in targets.values() for name in names.values()]
    ranged = rows.filter(pl.col("method") == used, pl.col("low").is_not_null())
    inside = ranged.group_by("size", "history", "target").agg(
        100 * pl.col("actual").is_between("low", "high").mean()
    )
    shares = {tuple(row[:3]): row[3] for row in inside.iter_rows()}
    held = [
        [f"{size:,}", str(history)] + [_percent(shares.get((size, history, t))) for t in targets]
        for size, history in sorted(books)
        if any((size, history, t) in shares for t in targets)
    ]
    sizes = sorted({size for size, _ in books})
    weights = sorted(int(m[6:]) for m in rows["method"].unique() if m.startswith("model_"))
    every = found.group_by("size", "method").agg(pl.col("error").mean())
    means = {tuple(row[:2]): row[2] for row in every.iter_rows()}
    tried = [
        [str(weight), *(_percent(means[size, f"model_{weight}"]) for size in sizes)]
        for weight in weights
    ]
    return [
        "## The lender tool on small books",
        "Most lenders have far fewer loans than these pools. So we took random samples of loans, "
        "gave the lender tool only their last months as a loan file, and compared its forecast "
        "with what those loans did in the next 12 months. The built-in model came from the time "
        "before. New loans are not part of this test.",
        'The error for 12 months in total. "Without" means only the moves in the file. "Same as '
        'before" keeps the last three months: the same share of the balance is paid or lost, and '
        "the balance shrinks as fast as it did. A file with three months has only two of these.",
        markdown(["Loans", "Months in the file", "Books", *heads], lines),
        "The share of single months in which the result was inside the range, which should be "
        f"{RANGE:.0%}.",
        markdown(["Loans", "Months in the file", *targets.values()], held),
        *(_usual_part(ranged, targets) if "luck" in rows.columns else []),
        "The built-in model counts as much as a fixed number of the user's own loans in each "
        f"group. The tool uses {used[6:]}. This is the average error for other numbers.",
        markdown(["Counts as", *(f"{size:,} loans" for size in sizes)], tried),
    ]


def _speed_part(folder: Path) -> list[str]:
    """How long the browser needs, and what a rebuild costs in machine time."""
    parts = ["## Speed and machine time"]
    if (folder / "speed.json").exists():
        found = json.loads((folder / "speed.json").read_text())
        parts.append(
            f"A file with {found['loans']:,} loans and {found['months']} months "
            f"({found['rows']:,} rows) takes {found['seconds_to_read']:.0f} seconds to read and "
            f"{found['seconds_to_result']:.0f} seconds from the check to the full result, with "
            "three scenarios, the provision and the test on the past. This was measured in a real "
            f"browser on a machine with {found['processor_threads']} processor threads. Our target "
            "is less than 30 seconds in total. The command is `node tools/measure-speed.ts` in the "
            "folder `web`."
        )
    if (folder / "minutes.json").exists():
        runs = json.loads((folder / "minutes.json").read_text())
        parts += [
            "All heavy work runs on the free machines that GitHub gives to public repos. These are "
            "the machine minutes of the newest good run of each workflow, all jobs added up. "
            "Counted by `tools/count_minutes.py`.",
            markdown(
                ["Workflow", "Day", "Jobs", "Minutes"],
                [[r["workflow"], r["day"], str(r["jobs"]), f"{r['minutes']:,}"] for r in runs],
            ),
        ]
    return parts if len(parts) > 1 else []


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
