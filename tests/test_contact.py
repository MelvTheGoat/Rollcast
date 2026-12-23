"""The random group test: fair groups, and a fair comparison later."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from rollcast.contact import (
    CONTACT,
    WAIT,
    ContactError,
    Member,
    compare,
    measure,
    outcomes,
    read_groups,
    split,
)

CASES = json.loads(Path("tests/cases/contact.json").read_text(encoding="utf-8"))
SCHEMA = {
    "loan_id": pl.String,
    "snapshot_date": pl.String,
    "status": pl.String,
    "next_status": pl.String,
    "balance": pl.Float64,
    "amount_paid": pl.Float64,
}


def _late(count: int) -> list[dict[str, Any]]:
    return [
        {"loan_id": f"L{n}", "days_late": 40, "balance": 1000.0 - n, "at_risk": 500.0 - n}
        for n in range(count)
    ]


@pytest.mark.parametrize("case", CASES["split"], ids=lambda case: case["name"])
def test_split_cases(case: dict[str, Any]) -> None:
    rows = split(case["late_loans"], case["made"], case["seed"], case["one_in"])
    assert [row["group"] for row in rows] == case["groups"]


@pytest.mark.parametrize("case", CASES["measure"], ids=lambda case: case["name"])
def test_measure_cases(case: dict[str, Any]) -> None:
    members = [Member(*values) for values in case["members"]]
    loans = pl.DataFrame(case["loans"], schema=SCHEMA).with_columns(
        pl.col("snapshot_date").str.to_date()
    )
    made = dt.date.fromisoformat(case["made"])
    assert [list(r) for r in outcomes(members, made, loans, case["gone_days"])] == case["results"]
    found = measure(members, made, loans, case["gone_days"])
    for name in ("until", "verdict", "contact_loans", "wait_loans"):
        assert found[name] == case[name]
    for name in ("paid", "defaults"):
        for group, value in case[name].items():
            assert found[name][group] == pytest.approx(value)


@pytest.mark.parametrize("one_in", [2, 5, 10])
def test_each_block_of_neighbours_has_one_loan_that_waits(one_in: int) -> None:
    rows = split(_late(200), "2026-01-31", 77, one_in)
    for start in range(0, 200, one_in):
        block = [row["group"] for row in rows[start : start + one_in]]
        assert block.count(WAIT) == 1


def test_every_place_is_picked_equally_often() -> None:
    rows = split(_late(50_000), "2026-01-31", 5, 5)
    waits = np.array([row["group"] == WAIT for row in rows]).reshape(-1, 5).mean(axis=0)
    np.testing.assert_allclose(waits, 0.2, atol=0.02)


def test_the_range_holds_the_true_effect_in_about_19_of_20_tests() -> None:
    random = np.random.default_rng(1)
    hits = 0
    for _ in range(400):
        groups = [WAIT] * 200 + [CONTACT] * 800
        members = [Member(str(n), group, 40, 100) for n, group in enumerate(groups)]
        paid = random.exponential(100, 1000) + np.array([0] * 200 + [25] * 800)
        found = compare(members, [(float(p), False) for p in paid])["paid"]
        hits += found["low"] <= 25 <= found["high"]
    assert 0.92 <= hits / 400 <= 0.98


def test_the_groups_file_can_be_read_back() -> None:
    rows = split(_late(6), "2026-01-31", 9, 3)
    members, made = read_groups(rows)
    assert made == dt.date(2026, 1, 31)
    assert [member.group for member in members] == [row["group"] for row in rows]


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{"loan_id": "1"}],
        [{**row, "group": "maybe"} for row in split(_late(2), "2026-01-31", 9, 2)],
    ],
)
def test_another_file_is_refused(rows: list[dict[str, Any]]) -> None:
    with pytest.raises(ContactError):
        read_groups(rows)


def test_a_loan_file_from_the_same_day_is_refused() -> None:
    member = Member("A", CONTACT, 40, 100)
    loans = pl.DataFrame([], schema=SCHEMA).with_columns(pl.col("snapshot_date").str.to_date())
    with pytest.raises(ContactError, match="no snapshot after"):
        outcomes([member], dt.date(2026, 1, 31), loans, 120)
