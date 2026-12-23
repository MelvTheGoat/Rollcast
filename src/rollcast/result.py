"""The result format, and the sums that every result must respect."""

import math
from typing import Any

from rollcast import spec
from rollcast.settings import SettingsError, check_settings

Result = dict[str, Any]


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=0.01)


def result_problems(result: Result) -> list[str]:
    """Return one line for each place where a result breaks the format or does not add up."""
    problems = spec.schema_problems("result", result)
    if problems:
        return problems
    try:
        check_settings(result["settings"])
    except SettingsError as error:
        problems += [f"settings.{line}" for line in str(error).splitlines()]
    if tuple(result["moves"]["statuses"]) != spec.statuses():
        problems.append("moves.statuses: wrong order")
    for status, row in zip(result["moves"]["statuses"], result["moves"]["chance"], strict=True):
        if not math.isclose(sum(row), 1, abs_tol=1e-9):
            problems.append(f"moves.chance: the row for {status} does not add up to 1")
    for scenario in result["scenarios"]:
        problems += _scenario_problems(scenario, result["book"]["balance"])
    provision = result["provision"]
    if not _same(sum(g["provision"] for g in provision["groups"]), provision["total"]):
        problems.append("provision.groups: do not add up to the total")
    owed = result["book"]["balance"] + result["book"]["default_balance"]
    if not _same(sum(g["balance"] for g in provision["groups"]), owed):
        problems.append("provision.groups: balances do not add up to the book")
    return problems


def _scenario_problems(scenario: Result, opening: float) -> list[str]:
    problems = []
    for step in scenario["steps"]:
        where = f"scenarios.{scenario['id']}.{step['date']}"
        cash = step["principal"] + step["interest"] + step["recoveries"]["value"]
        if not _same(cash, step["cash"]["value"]):
            problems.append(f"{where}: principal, interest and recoveries do not add up to cash")
        if not _same(
            step["defaults"]["value"] - step["recoveries"]["value"], step["net_loss"]["value"]
        ):
            problems.append(f"{where}: defaults less recoveries is not the net loss")
        closing = opening - step["principal"] - step["defaults"]["value"]
        if not _same(closing, step["balance"]):
            problems.append(f"{where}: the closing balance does not add up")
        opening = step["balance"]
        for name in ("cash", "recoveries", "defaults", "net_loss"):
            low, value, high = (step[name][k] for k in ("low", "value", "high"))
            if (low is None) != (high is None):
                problems.append(f"{where}.{name}: a range needs both ends")
            elif low is not None and not low <= value <= high:
                problems.append(f"{where}.{name}: the value is outside its range")
    return problems
