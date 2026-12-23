"""The checks a new model must pass, and going back to the one before."""

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from pipeline import promote
from pipeline.promote import accept, accuracy, back, fairness, newest, ranges
from pipeline.web import Web

EMPTY: dict[str, Any] = {"current": None, "used": [], "refused": []}


def book_of_tests(model_error: float, simple_error: float = 0.10, months: int = 60) -> pl.DataFrame:
    """Forecasts of 20 pools. The errors go up and down, so the middle error is zero."""
    rows = []
    for cik in range(20):
        for made in range(24_000, 24_000 + months):
            for target, size in (("cash", 1e6), ("defaults", 50.0), ("net_losses", 1e5)):
                for method, error in (("model", model_error), ("last_three_months", simple_error)):
                    sign = 1 if (cik + made) % 2 else -1
                    forecast = size * (1 + sign * error)
                    rows.append((cik, made, method, target, 3, forecast, size))
    names = ["cik", "made", "method", "target", "horizon", "forecast", "actual"]
    return pl.DataFrame(rows, schema=names, orient="row")


def passed(checks: list[promote.Check]) -> dict[str, bool]:
    return {
        name: all(c.passed for c in checks if c.name == name) for name in {c.name for c in checks}
    }


def test_a_better_model_passes_and_a_worse_one_does_not() -> None:
    good, bad = book_of_tests(0.05), book_of_tests(0.12)
    assert all(check.passed for check in accuracy(good, None))
    assert all(check.passed for check in accuracy(good, book_of_tests(0.05)))
    against_old = passed(accuracy(book_of_tests(0.07), good))
    assert against_old == {
        "better than the simple method": True,
        "not worse than the model in use": False,
    }
    assert not passed(accuracy(bad, None))["better than the simple method"]


def test_a_range_that_holds_too_few_results_is_found() -> None:
    assert all(check.passed for check in ranges(book_of_tests(0.05)))
    sudden = book_of_tests(0.05).with_columns(
        actual=pl.when(pl.col("made") >= 24_040).then(3 * pl.col("actual")).otherwise("actual")
    )
    assert not any(check.passed for check in ranges(sudden))


def test_no_group_may_be_judged_much_riskier_than_it_is() -> None:
    every = {"group": "all loans", "expected": 1000.0, "real": 1000.0}
    low = {"group": "low", "expected": 500.0, "real": 480.0}
    unfair = {"group": "high", "expected": 700.0, "real": 400.0}
    small = {"group": "few", "expected": 90.0, "real": 10.0}
    assert passed(fairness([every, low, small])) == {"equally right for each group": True}
    assert passed(fairness([every, low, unfair])) == {"equally right for each group": False}
    # If all loans are off by the same share, that is not a question of fairness.
    double = [group | {"expected": 2 * group["expected"]} for group in (every, low)]  # type: ignore[operator]
    assert passed(fairness(double)) == {"equally right for each group": True}
    assert not fairness([])[0].passed


def test_going_back_uses_the_model_before_and_refuses_the_last_one() -> None:
    state = accept(accept(EMPTY, "model-2026-12-23"), "model-2027-01-25")
    assert state["current"] == "model-2027-01-25"
    names = ["model-2026-12-23", "model-2027-01-25", "models", "economy"]
    assert newest(names, state) is None
    after = back(state)
    assert after["current"] == "model-2026-12-23"
    assert newest(names, after) is None
    assert newest([*names, "model-2027-04-25"], after) == "model-2027-04-25"
    with pytest.raises(ValueError, match="out of use"):
        accept(after, "model-2027-01-25")
    with pytest.raises(ValueError, match="no earlier model"):
        back(after)


def test_the_command_changes_the_state_and_the_built_in_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def save(_: object, url: str, target: Path) -> None:
        target.write_text(url)

    monkeypatch.setattr(Web, "save", save)
    state, model = tmp_path / "model.json", tmp_path / "car_loans.json"
    places = ["--state", str(state), "--built-in", str(model)]
    for name in ("model-2026-12-23", "model-2027-01-25"):
        monkeypatch.setattr("sys.argv", ["promote", "accept", "--name", name, *places])
        assert promote.main() == 0
        assert model.read_text().endswith(f"/{name}/car_loans.json")
    monkeypatch.setattr("sys.argv", ["promote", "back", *places])
    assert promote.main() == 0
    assert model.read_text().endswith("/model-2026-12-23/car_loans.json")
    assert json.loads(state.read_text())["refused"] == ["model-2027-01-25"]
