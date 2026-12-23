"""Whole forecasts, from a file to a result."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from rollcast.forecast import ForecastError, actual_flows, make_forecast
from rollcast.loans import CheckedLoans, check_loans
from rollcast.mapping import guess_mapping
from rollcast.reader import Table, read_table
from rollcast.result import result_problems
from rollcast.settings import merge_settings
from rollcast.work import open_file

SAMPLES = Path("web/public/samples")
CARS = read_table(SAMPLES / "sample-car-loans.csv")
MOVES = [
    [0.95, 0.05, 0, 0, 0, 0, 0],
    [0.4, 0.2, 0.4, 0, 0, 0, 0],
    [0.2, 0.1, 0.2, 0.5, 0, 0, 0],
    [0.1, 0, 0.1, 0.2, 0.6, 0, 0],
    [0.1, 0, 0, 0, 0.5, 0.4, 0],
]


def _check(table: Table, **changes: Any) -> CheckedLoans:
    settings = merge_settings(changes) if changes else None
    return check_loans(table, guess_mapping(table).mapping, settings)


@pytest.fixture(scope="module")
def cars() -> Any:
    return make_forecast(_check(CARS))


@pytest.mark.parametrize("path", sorted(SAMPLES.iterdir()), ids=lambda path: path.stem)
def test_every_sample_gives_a_result_that_adds_up(path: Path) -> None:
    result = make_forecast(_check(read_table(path)))
    assert result_problems(json.loads(json.dumps(result))) == []
    assert result["backtest"] is not None


def test_worse_scenarios_lose_more(cars: Any) -> None:
    losses = [sum(s["net_loss"]["value"] for s in x["steps"]) for x in cars["scenarios"]]
    assert losses == sorted(losses)
    provisions = [x["provision"] for x in cars["provision"]["by_scenario"]]
    assert provisions == sorted(provisions)


def test_the_provision_is_the_weighted_scenarios(cars: Any) -> None:
    weights = {s["id"]: s["weight"] for s in cars["settings"]["scenarios"]}
    parts = [weights[x["id"]] * x["provision"] for x in cars["provision"]["by_scenario"]]
    assert sum(parts) == pytest.approx(cars["provision"]["total"])


def test_lifetime_loss_is_not_below_the_three_stages(cars: Any) -> None:
    cecl = make_forecast(_check(CARS, provision={"style": "cecl"}))["provision"]
    assert [group["id"] for group in cecl["groups"]] == ["all"]
    assert cecl["total"] >= cars["provision"]["total"]


def test_the_test_on_the_past_cannot_see_the_hidden_months(cars: Any) -> None:
    """Change every number in the hidden months. The old forecast must not move."""
    checked = _check(CARS)
    assert checked.loans is not None
    cut = checked.loans.filter(pl.col("period") == -3)["snapshot_date"].max()
    assert isinstance(cut, dt.date)
    mapping = guess_mapping(CARS).mapping.columns
    rows = checked.loans.filter(pl.col("snapshot_date") > cut)["__row"]
    hidden = pl.col("__row").is_in(rows.implode())
    numbers = [mapping[name] for name in ("balance", "interest_rate", "amount_paid")]
    changed = CARS.frame.with_columns(
        pl.when(hidden).then(pl.lit("7")).otherwise(pl.col(name)).alias(name) for name in numbers
    )
    other = make_forecast(_check(Table(changed, CARS.separator)))
    before = [row["forecast"] for row in cars["backtest"]["rows"]]
    after = [row["forecast"] for row in other["backtest"]["rows"]]
    # Adding in another order can change the last digit, so allow one part in a trillion.
    assert after == pytest.approx(before, rel=1e-12)
    assert [r["actual"] for r in cars["backtest"]["rows"]] != [
        r["actual"] for r in other["backtest"]["rows"]
    ]


def test_late_loans_are_ranked_by_money_at_risk(cars: Any) -> None:
    risks = [loan["at_risk"] for loan in cars["late_loans"]]
    assert risks == sorted(risks, reverse=True)
    assert all(0 < len(loan["reasons"]) <= 3 for loan in cars["late_loans"])


def _one_snapshot() -> Table:
    text = "Loan ID,Balance,Days Late,Interest Rate,Scheduled Payment,Months Left\n"
    text += "A,1000,0,12,100,11\nB,500,45,12,50,11\n"
    return read_table(text.encode(), "x.csv")


def test_one_file_with_no_history_needs_typed_moves() -> None:
    table = _one_snapshot()
    date = dt.date(2024, 1, 31)
    mapping = guess_mapping(table).mapping
    alone = merge_settings({"built_in_model": "none"})
    with pytest.raises(ForecastError, match="type in your own chances"):
        make_forecast(check_loans(table, mapping, alone, report_date=date))
    typed = merge_settings({"typed_moves": MOVES, "recovery": {"share": 0.3, "steps": 6}})
    result = make_forecast(check_loans(table, mapping, typed, report_date=date))
    assert result_problems(json.loads(json.dumps(result))) == []
    assert result["moves"]["own_weight"] == 0
    assert result["moves"]["chance"][:5] == [pytest.approx(row) for row in MOVES]
    assert result["scenarios"][0]["steps"][0]["cash"]["low"] is None
    assert any("not been tested on your loans" in text for text in result["warnings"])


def test_one_file_with_no_history_can_use_the_built_in_model() -> None:
    table = _one_snapshot()
    date = dt.date(2024, 1, 31)
    result = make_forecast(check_loans(table, guess_mapping(table).mapping, report_date=date))
    assert result_problems(json.loads(json.dumps(result))) == []
    assert result["moves"]["own_weight"] == 0
    assert result["moves"]["built_in"] == "car_loans"
    warnings = " ".join(result["warnings"])
    assert "uses only the built-in model" in warnings
    assert "not been tested on your loans" in warnings
    assert "If your loans are of another kind" in warnings


def test_a_stopped_file_gives_a_clear_error() -> None:
    table = read_table(b"a,b\n1,2\n", "x.csv")
    with pytest.raises(ForecastError, match="must be fixed first"):
        make_forecast(check_loans(table, guess_mapping(table).mapping))


def test_money_from_failed_loans_counts_even_without_a_row_the_month_before() -> None:
    """Many lenders list a failed loan only in months when money comes in."""
    head = "loan_id,snapshot_date,balance,days_late,interest_rate,scheduled_payment,months_left"
    lines = [head + ",lender_status,recovered_amount\n"]
    for month in range(1, 6):
        lines.append(f"A,2026-{month:02}-28,{1000 - 50 * month},0,0.1,60,20,active,0\n")
    lines.append("B,2026-01-28,900,0,0.1,60,20,active,0\n")
    lines.append("B,2026-02-28,0,130,0.1,60,20,charged off,300\n")
    lines.append("B,2026-05-28,0,130,0.1,60,20,charged off,70\n")
    loans = open_file("".join(lines).encode(), "book.csv").checked.loans
    assert loans is not None
    back = [
        flow["defaults"] - flow["net_loss"]
        for flow in (actual_flows(loans, None, period, 12.0) for period in range(-3, 1))
    ]
    assert back == [300.0, 0.0, 0.0, 70.0]
