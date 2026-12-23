"""Small examples worked out by hand. The browser engine runs the same file."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from rollcast.economy import unemployment_path
from rollcast.forecast import make_backtest, step_dates
from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.moves import SameForAll, add_next_values, keep_order, learn_moves, planned_payments
from rollcast.project import Book, project
from rollcast.provision import expected_loss, old_default_loss
from rollcast.ranges import random_numbers
from rollcast.reader import read_table
from rollcast.recovery import OldDefaults, recoveries
from rollcast.settings import default_settings, merge_settings
from rollcast.values import percent

CASES = json.loads(Path("tests/cases/engine.json").read_text(encoding="utf-8"))


def _each(kind: str) -> pytest.MarkDecorator:
    return pytest.mark.parametrize(
        "case", CASES[kind], ids=lambda case: case.get("name", str(case.get("expected")))
    )


def _array(values: Any) -> Any:
    return np.array(values, dtype=np.float64)


def _book(loans: list[dict[str, float]]) -> Book:
    names = ("balance", "rate", "payment", "steps_left", "status")
    return Book(*(_array([loan[name] for loan in loans]) for name in names))


def _old(loans: list[dict[str, float]]) -> OldDefaults:
    return OldDefaults(
        *(_array([loan[name] for loan in loans]) for name in ("lost", "age", "balance", "rate"))
    )


def _close(value: Any) -> Any:
    return pytest.approx(value, rel=1e-9, abs=1e-9)


@_each("projection")
def test_projection(case: Any) -> None:
    moving = SameForAll([_array(case["chance"])] * case["steps"])
    totals = project(_book(case["loans"]), moving, _array(case["payments"]))
    for name, expected in case["expected"].items():
        assert getattr(totals, name) == _close(expected), name


@_each("recoveries")
def test_recoveries(case: Any) -> None:
    found = recoveries(_array(case["curve"]), case["defaults"], _old(case["old"]))
    assert found == _close(case["expected"])


@_each("expected_loss")
def test_expected_loss(case: Any) -> None:
    settings = merge_settings({"provision": {"discount": case["discount"]}})
    moving = SameForAll([_array(case["chance"])] * case["steps"])
    for stage, expected in ((1, case["early"]), (2, case["lifetime"])):
        loss = expected_loss(
            _book([case["loan"]]),
            moving,
            _array(case["payments"]),
            _array(case["curve"]),
            settings,
            np.array([stage]),
        )
        assert loss.tolist() == _close([expected])


@_each("old_default_loss")
def test_old_default_loss(case: Any) -> None:
    found = old_default_loss(_old(case["old"]), _array(case["curve"]), case["discount"])
    assert found == _close(case["expected"])


@_each("moves")
def test_moves(case: Any) -> None:
    table = read_table(case["text"].encode(), "x.csv")
    checked = check_loans(table, guess_mapping(table).mapping)
    assert checked.loans is not None
    moves = learn_moves(add_next_values(checked.loans), checked.settings)
    rows = len(case["seen"])
    assert moves.seen[:rows].tolist() == case["seen"]
    for found, expected in zip(moves.chance.tolist(), case["chance"], strict=False):
        assert found == _close(expected)
    assert moves.own_weight == _close(case["own_weight"])


@_each("keep_order")
def test_keep_order(case: Any) -> None:
    found = keep_order(_array(case["chance"]), _array(case["weights"]))
    assert found.ravel().tolist() == _close(_array(case["expected"]).ravel().tolist())


@_each("unemployment_path")
def test_unemployment_path(case: Any) -> None:
    path = unemployment_path(case["peak"], case["steps"], case["time_step"])
    assert {step: path[int(step) - 1] for step in case["at"]} == _close(case["at"])


@_each("planned_payments")
def test_planned_payments(case: Any) -> None:
    found = planned_payments(default_settings(case["time_step"]))
    assert found.ravel().tolist() == _close(_array(case["expected"]).ravel().tolist())


@_each("random_numbers")
def test_random_numbers(case: Any) -> None:
    assert random_numbers(case["seed"], len(case["expected"])) == case["expected"]


@_each("backtest")
def test_backtest(case: Any) -> None:
    table = read_table(case["text"].encode(), "x.csv")
    found, note = make_backtest(check_loans(table, guess_mapping(table).mapping))
    assert note is None
    assert found is not None
    rows = [row for row in found["rows"] if row["measure"] == case["measure"]]
    assert [row["actual"] for row in rows] == _close(case["actual"])
    assert [row["simple_method"] for row in rows] == _close(case["simple_method"])


@_each("percent")
def test_percent(case: Any) -> None:
    assert percent(case["share"], case["places"]) == case["expected"]


@_each("step_dates")
def test_step_dates(case: Any) -> None:
    dates = step_dates(dt.date.fromisoformat(case["start"]), case["steps"], case["time_step"])
    assert [date.isoformat() for date in dates] == case["expected"]
