"""Run the Python engine and the browser engine on the same random books and compare them.

The books are made up. Many are messy on purpose: odd dates, missing cells, copies and gaps.

Run: uv run python -m tools.compare_engines [--books 150] [--seed 1] [--keep folder]
"""

import argparse
import io
import json
import math
import random
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import polars as pl

from rollcast.change import explain_last_step
from rollcast.forecast import ForecastError, make_forecast
from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.reader import ReadError, read_table
from rollcast.settings import Settings, merge_settings

ROOT = Path(__file__).parent.parent
CLOSE = 1e-7
STARTER = [
    [0.93, 0.07, 0, 0, 0, 0, 0],
    [0.4, 0.2, 0.4, 0, 0, 0, 0],
    [0.2, 0.1, 0.2, 0.5, 0, 0, 0],
    [0.1, 0, 0.1, 0.2, 0.5, 0.1, 0],
    [0.1, 0, 0, 0, 0.5, 0.4, 0],
]
Row = dict[str, Any]


def month_end(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def make_book(rng: random.Random, weekly: bool) -> list[Row]:
    """Loans that move at random between on time, late, default and paid off."""
    steps, count = rng.choice([1, 2, 4, 6, 7, 9, 14]), rng.choice([1, 3, 20, 60, 120])
    step_days, a_year = (7, 365.25 / 7) if weekly else (30, 12)
    days = [
        date(2025, 1, 3) + timedelta(days=7 * n) if weekly else month_end(2025, n + 1)
        for n in range(steps)
    ]
    worse = rng.choice([0.03, 0.1, 0.25])
    kinds = rng.choice([["car", "home"], ["small business loan", "car"], ["Term Loan (SME)"]])
    rows = []
    for number in range(count):
        rate = rng.choice([0, 0.05, 0.12, 0.3, 0.9])
        balance, left = rng.uniform(100, 50_000), rng.randint(1, 60)
        each = rate / a_year
        pay = balance / left if each == 0 else balance * each / (1 - (1 + each) ** -left)
        end = days[0] + timedelta(days=round(left * (7 if weekly else 30.44)))
        late = 0
        started = days[0] - timedelta(days=rng.randint(0, 900))
        first_amount, score = round(balance * rng.uniform(1, 2), 2), rng.randint(300, 850)
        value = round(first_amount * rng.uniform(0.6, 2), 2)
        for day in days[rng.choice([0, 0, 0, 1, 3]) :]:
            row = {
                "Loan ID": f"L{number:03}",
                "Snapshot Date": day,
                "Balance": round(balance, 2),
                "Days Late": late * step_days + (rng.randint(0, step_days - 1) if late else 0),
                "Interest Rate": round(rate * 100, 4),
                "Scheduled Payment": round(pay, 2),
                "End Date": end,
                "Start Date": started,
                "Product": rng.choice(kinds) if number % 3 else kinds[0],
                "Status": "Active",
                "Amount Paid": 0.0,
                "Charged Off Amount": 0.0,
                "Recovered Amount": 0.0,
                "Original Amount": first_amount,
                "Credit Score": score,
                "Collateral Value": value,
                "Payments Extended": rng.choice([0, 0, 0, 1]),
            }
            rows.append(row)
            draw = rng.random()
            if draw < worse:
                late += 1
            elif late and draw < worse + 0.4:
                paid = pay * (late + 1)
                late = 0
                balance = max(0.0, balance * (1 + each) - paid)
                row["Amount Paid"] = round(paid, 2)
            elif not late:
                paid = balance * (1 + each) if draw > 0.99 else pay
                balance = max(0.0, balance * (1 + each) - paid)
                row["Amount Paid"] = round(paid, 2)
            if late >= rng.choice([4, 6]):
                row.update({"Status": "Charged Off", "Charged Off Amount": round(balance, 2)})
                if rng.random() < 0.5:
                    rows.append({**row, "Snapshot Date": day, "Recovered Amount": 50.0})
                break
            if balance < 0.01 or (draw > 0.98 and rng.random() < 0.5):
                break
    return rows


def make_messy(rng: random.Random, rows: list[Row]) -> list[Row]:
    """Damage a few cells, copy a few rows and drop a few others."""
    odd: dict[str, list[Any]] = {
        "Loan ID": ["", "Total", " L001 "],
        "Snapshot Date": ["", "soon", "2025-02"],
        "Balance": ["", "-20", "(35.50)", "x", "0", "$1,200.10"],
        "Days Late": ["", "-3", "31-60", "90+", "current", "<30"],
        "Interest Rate": ["", "-1", "5000", "9.5%"],
        "Scheduled Payment": ["", "0", "0.01"],
        "End Date": ["", "2020-01-31", "31 Dec 2027"],
        "Start Date": ["", "2030-01-01"],
        "Product": ["", "truck"],
        "Status": ["", "paid off", "written off", "odd word", "closed"],
        "Amount Paid": ["", "12"],
        "Charged Off Amount": ["", "100"],
        "Recovered Amount": ["", "-5", "20"],
        "Original Amount": ["", "0"],
        "Credit Score": ["", "290", "0", "700"],
        "Collateral Value": ["", "0"],
        "Payments Extended": ["", "2"],
    }
    result = []
    for row in rows:
        if rng.random() < 0.02:
            continue
        damaged = {k: rng.choice(odd[k]) if rng.random() < 0.02 else v for k, v in row.items()}
        result.append(damaged)
        if rng.random() < 0.02:
            result.append(dict(damaged))
    return result


def make_settings(rng: random.Random, weekly: bool) -> Settings | None:
    if rng.random() < 0.4:
        return None
    changes: Settings = {"time_step": "week" if weekly else "month"}
    if rng.random() < 0.4:
        changes["typed_moves"] = STARTER
    if rng.random() < 0.4:
        changes["recovery"] = {"share": rng.choice([0, 0.3, 1]), "steps": rng.choice([None, 1, 9])}
    if rng.random() < 0.5:
        changes["provision"] = {
            "style": rng.choice(["ifrs9", "cecl"]),
            "discount": rng.choice(["loan_rate", "none"]),
            "stage_3_days": rng.choice([45, 60, 90]),
        }
    if rng.random() < 0.3:
        changes["built_in_model"] = rng.choice(["none", "car_loans", "small_business"])
    if rng.random() < 0.3:
        changes["steps"] = rng.choice([1, 7, 36])
    if rng.random() < 0.3:
        changes["unemployment_effect"] = rng.choice([0, 0.05, 0.4])
    return changes


def write_book(folder: Path, name: str, rng: random.Random) -> None:
    weekly = rng.random() < 0.3
    rows = make_book(rng, weekly)
    if rng.random() < 0.7:
        rows = make_messy(rng, rows)
    names = list(rows[0]) if rows else ["Loan ID", "Balance"]
    optional = ["Start Date", "Product", "Status", "Amount Paid", "Recovered Amount"]
    optional += ["Original Amount", "Credit Score", "Collateral Value", "Payments Extended"]
    names = [n for n in names if n not in optional or rng.random() < 0.8]
    if rng.random() < 0.05:
        names.remove("Balance")
    kind = rng.choice(["csv", "csv", "csv", "xlsx", "parquet"])
    separator = rng.choice([",", ";", "\t"])
    style = rng.choice(["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%y"])
    texts = [
        [v.strftime(style) if isinstance(v, date) else str(v) for v in (row[n] for n in names)]
        for row in rows
    ]
    path = folder / f"{name}.{kind}"
    if kind == "csv":
        top = ["Loan book", ""] if rng.random() < 0.2 else []
        lines = [separator.join(line) for line in [names, *texts]]
        end = rng.choice(["\n", "\r\n"])
        path.write_bytes(end.join([*top, *lines, ""]).encode())
    else:
        frame = pl.DataFrame(texts, schema=dict.fromkeys(names, pl.String), orient="row")
        numbers = [n for n in ("Balance", "Interest Rate") if n in names]
        if rows and rng.random() < 0.5:
            frame = frame.with_columns(pl.col(n).cast(pl.Float64, strict=False) for n in numbers)
            days = pl.col("Snapshot Date").str.to_date(style, strict=False)
            frame = frame.with_columns(days)
        if kind == "parquet":
            frame.write_parquet(path, row_group_size=rng.choice([7, 100_000]))
        else:
            frame.write_excel(path)
    if (settings := make_settings(rng, weekly)) is not None:
        (folder / f"{name}.settings.json").write_text(json.dumps(settings))


def run_python(path: Path) -> Any:
    """The answer of the Python engine, in the same shape as the browser engine writes it."""
    settings_path = path.with_name(f"{path.stem}.settings.json")
    settings = None
    if settings_path.exists():
        settings = merge_settings(json.loads(settings_path.read_text()))
    try:
        table = read_table(path)
    except ReadError as error:
        return {"error": str(error)}
    guess = guess_mapping(table)
    checked = check_loans(
        table, guess.mapping, settings, date_order_unclear=guess.date_order_unclear
    )
    found: dict[str, Any] = {
        "mapping": {"columns": guess.mapping.columns, "options": guess.mapping.options},
        "sure": sorted(guess.sure),
        "problems": [problem.as_dict() for problem in checked.problems],
        "loans": None,
    }
    if checked.loans is not None:
        columns = ["__row", "loan_id", "snapshot_date", "period", "status", "next_status"]
        columns += ["balance", "days_late", "interest_rate", "scheduled_payment", "steps_left"]
        day = pl.col("snapshot_date").cast(pl.String)
        found["loans"] = checked.loans.select(columns).with_columns(day).to_dict(as_series=False)
    try:
        found["result"] = make_forecast(checked)
    except ForecastError as error:
        found["error"] = str(error)
    else:
        try:
            found["change"] = explain_last_step(checked)
        except ForecastError as error:
            found["change"] = str(error)
    return json.loads(json.dumps(found))


def differences(python: Any, browser: Any, path: str = "", size: float = 0.0) -> Iterator[str]:
    """Every place where the two answers differ. Numbers may differ by a hair."""
    if isinstance(python, dict) and isinstance(browser, dict):
        for key in python.keys() | browser.keys():
            if key not in python or key not in browser:
                yield f"{path}.{key} is only in one of them"
            else:
                yield from differences(python[key], browser[key], f"{path}.{key}", size)
    elif isinstance(python, list) and isinstance(browser, list):
        if len(python) != len(browser):
            yield f"{path} has {len(python)} and {len(browser)} items"
            return
        for i, (a, b) in enumerate(zip(python, browser, strict=True)):
            yield from differences(a, b, f"{path}.{i}", size)
    elif isinstance(python, bool | str | None) or isinstance(browser, bool | str | None):
        if python != browser:
            yield f"{path}: {python!r} and {browser!r}"
    elif not math.isclose(python, browser, rel_tol=CLOSE, abs_tol=CLOSE * max(1.0, size)):
        yield f"{path}: {python!r} and {browser!r}"


def compare(folder: Path) -> tuple[int, int, list[str]]:
    """Run both engines on a folder. Return the counts and the differences."""
    files = sorted(p for p in folder.iterdir() if p.suffix in (".csv", ".xlsx", ".parquet"))
    node = ["node", "--disable-warning=ExperimentalWarning", "tools/run-engine.ts", str(folder)]
    browser = subprocess.Popen(node, cwd=ROOT / "web")  # noqa: S603
    # Start fresh processes: a copy of this one could stop dead inside Polars.
    with ProcessPoolExecutor(mp_context=get_context("spawn")) as pool:
        answers = list(pool.map(run_python, files, chunksize=4))
    if browser.wait():
        raise RuntimeError("The browser engine stopped with an error.")
    found, forecasts = [], 0
    for path, python in zip(files, answers, strict=True):
        other = json.loads(path.with_name(f"{path.stem}.browser.json").read_text())
        owed = python.get("result", {}).get("book", {}).get("balance", 0.0)
        forecasts += "result" in python
        found += [f"{path.name}{line}" for line in differences(python, other, size=owed)]
    return len(files), forecasts, found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--books", type=int, default=150)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--keep", type=Path, help="Keep the files in this folder.")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        folder = options.keep or Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        for number in range(options.books):
            rng = random.Random(options.seed * 100_000 + number)  # noqa: S311
            write_book(folder, f"book-{number:04}", rng)
        messy = (ROOT / "web/tests/files").glob("messy-*")
        for sample in [*(ROOT / "web/public/samples").iterdir(), *messy]:
            (folder / sample.name).write_bytes(sample.read_bytes())
        files, forecasts, found = compare(folder)
    out = io.StringIO()
    print(f"{files} files, {forecasts} forecasts, {len(found)} differences", file=out)
    print("\n".join(found[:40]), file=out)
    sys.stdout.write(out.getvalue())
    return 1 if found or not forecasts else 0


if __name__ == "__main__":
    sys.exit(main())
