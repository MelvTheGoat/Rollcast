"""Train a model on the user's own loans."""

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from rollcast import cli
from rollcast.built_in import LOAN_FACTS, TIME_FACTS, load, load_file, read, read_own
from rollcast.fit import NAMES, PARTS, add_to
from rollcast.pack import Leaf, Split, add_trees, pack
from rollcast.trees import STATUSES, Trees

DAYS = [0, 15, 45, 75, 105]


def _book(path: Path, months: int, odd: bool) -> Path:
    """If odd, only loans with a low payment become late, which the built-in model does not expect.
    Otherwise all loans have the same chances."""
    random = np.random.default_rng(5)
    rows = []
    days = pl.date_range(dt.date(2023, 1, 1), dt.date(2026, 1, 1), "1mo", eager=True)
    for loan in range(1500):
        weak = loan % 4 == 0
        late, balance = 0, 10_000.0
        for day in days.dt.month_end()[:months]:
            due = 100 if weak else 300
            rows.append((f"L{loan}", day, balance, DAYS[late], 0.1, due, 700 - loan % 7))
            chance = (0.35 if weak else 0.002) if odd else 0.05
            if random.random() < chance:
                late += 1
                if late > 4:
                    break
            elif random.random() < 0.5:
                late = 0
            balance -= 90.0
    names = ["loan_id", "snapshot_date", "balance", "days_late", "interest_rate"]
    names += ["scheduled_payment", "credit_score"]
    pl.DataFrame(rows, schema=names, orient="row").with_columns(
        months_left=pl.lit(60),
        original_amount=pl.lit(12_000.0),
        start_date=pl.lit(dt.date(2022, 6, 1)),
    ).write_csv(path)
    return path


def test_a_model_that_is_better_is_kept_and_can_be_used(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    book, own = _book(tmp_path / "book.csv", 14, odd=True), tmp_path / "own.json"
    assert cli.main(["fit", str(book), "--out", str(own), "--json"]) == cli.DONE
    test = json.loads(capsys.readouterr().out)
    assert test["kept"]
    assert test["hidden_months"] == 3
    assert test["own_error"] + 2 * test["luck"] < test["built_in_error"]
    saved = json.loads(own.read_text())
    assert saved["test"] == test
    assert saved["trained_to"] == "2024-02"

    assert cli.main(["forecast", str(book), "--model", str(own), "--json"]) == cli.DONE
    result = json.loads(capsys.readouterr().out)
    assert result["moves"]["built_in"] == "own"
    assert result["backtest"] is None
    assert any("has already seen these months" in text for text in result["warnings"])


def test_a_model_that_is_no_better_is_not_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    book, own = _book(tmp_path / "book.csv", 13, odd=False), tmp_path / "own.json"
    assert cli.main(["fit", str(book), "--out", str(own)]) == cli.DONE
    text = capsys.readouterr().out
    assert ("no file was written" in text) == (not own.exists())


def test_training_needs_a_year(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    book = _book(tmp_path / "book.csv", 8, odd=False)
    code = cli.main(["fit", str(book), "--out", str(tmp_path / "own.json")])
    assert code == cli.NOT_ENOUGH
    assert "at least 12 monthly snapshots. This file has 8" in capsys.readouterr().err


def test_without_the_library_it_says_what_to_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(sys.modules, "rollcast.fit", raising=False)
    monkeypatch.setitem(sys.modules, "xgboost", None)
    book = _book(tmp_path / "book.csv", 3, odd=False)
    code = cli.main(["fit", str(book), "--out", str(tmp_path / "own.json")])
    assert code == cli.WRONG_COMMAND
    assert "uv sync --extra fit" in capsys.readouterr().err


def test_a_file_that_is_not_a_model_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong = tmp_path / "wrong.json"
    wrong.write_text("[]")
    book = _book(tmp_path / "book.csv", 3, odd=False)
    assert cli.main(["forecast", str(book), "--model", str(wrong)]) == cli.WRONG_COMMAND
    assert "is not a model made with rollcast fit" in capsys.readouterr().err


def test_two_lists_of_trees_add_up() -> None:
    """Each list may use facts that the other one does not have."""
    leaf = Leaf(0.5)

    def trees(fact: str, limit: float) -> list[list[Split | Leaf]]:
        right = Split(fact, limit + 1, False, Leaf(2.0), Leaf(3.0))
        split = Split(fact, limit, True, Leaf(1.0), right)
        return [[split, leaf] if status % 2 else [leaf] for status in range(STATUSES)]

    names = ["a", "b", "c"]
    first, second = pack(names, trees("b", 1.0)), pack(names, trees("c", 4.0))
    both = add_trees(first, second)
    assert both["facts"] == ["b", "c"]
    values = np.random.default_rng(2).uniform(0, 7, (200, 2)).astype(np.float32)
    values[::9, 1] = np.nan
    expected = Trees.read(first).scores(values[:, :1]) + Trees.read(second).scores(values[:, 1:])
    assert np.array_equal(Trees.read(both).scores(values), expected)


def test_training_adds_to_the_scores_of_the_first_model() -> None:
    """Loans with a high score are all paid off here, so their chance of that must rise."""
    random = np.random.default_rng(1)
    size = 4000
    rows = pl.DataFrame({name: random.integers(0, 9, size) / 1.0 for name in NAMES}).with_columns(
        pl.Series("loan_id", [f"L{n}" for n in range(size)]),
        pl.Series("from", random.integers(0, 5, size)),
        pl.Series("weight", np.ones(size)),
    )
    rows = rows.with_columns(
        pl.when(pl.col("score") > 4).then(6).otherwise(0).alias("to"),
        pl.col("from").cast(pl.Float64).alias("status"),
        pl.col("from").cast(pl.Float64).alias("status_for_time"),
    )
    base = load("car_loans")
    new = add_to(base, rows, random)
    files = load_file("car_loans")
    whole = read("own", {**files, **{name: add_trees(files[name], new[name]) for name in PARTS}})
    scores = whole.loan.scores(rows) + whole.time.scores(rows)
    before = base.loan.scores(rows) + base.time.scores(rows)
    gain = (scores - before)[:, 6]
    assert (
        gain[rows["score"].to_numpy() > 4].mean() > gain[rows["score"].to_numpy() <= 4].mean() + 1
    )
    assert set(new["loan"]["facts"]) <= {"status", *LOAN_FACTS}
    assert set(new["time"]["facts"]) <= {"status_for_time", *TIME_FACTS}


def test_the_model_can_be_read_again(tmp_path: Path) -> None:
    path = tmp_path / "same.json"
    path.write_text(json.dumps(load_file("car_loans")))
    assert read_own(path).id == "own"
