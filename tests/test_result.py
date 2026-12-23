import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from rollcast import spec
from rollcast.result import result_problems

GOOD = json.loads(Path("tests/cases/result.json").read_text(encoding="utf-8"))


def test_the_example_follows_the_format() -> None:
    assert result_problems(GOOD) == []


def _step(result: Any) -> Any:
    return result["scenarios"][0]["steps"][0]


@pytest.mark.parametrize(
    ("spoil", "named"),
    [
        (lambda r: r.pop("case"), "case"),
        (lambda r: r["moves"]["chance"][0].__setitem__(0, 0.9), "does not add up to 1"),
        (lambda r: _step(r).update(principal=90), "do not add up to cash"),
        (lambda r: _step(r)["net_loss"].update(value=30), "is not the net loss"),
        (lambda r: _step(r).update(balance=1400), "closing balance"),
        (lambda r: _step(r)["cash"].update(low=130), "outside its range"),
        (lambda r: _step(r)["cash"].update(low=None), "needs both ends"),
        (lambda r: r["provision"].update(total=70), "do not add up to the total"),
        (lambda r: r["provision"]["groups"][0].update(balance=1), "add up to the book"),
        (lambda r: r["settings"].update(default_days=100), "settings.default_days"),
    ],
)
def test_a_spoiled_result_is_caught(spoil: Callable[[Any], object], named: str) -> None:
    result = copy.deepcopy(GOOD)
    spoil(result)
    assert any(named in problem for problem in result_problems(result))


def test_the_lists_in_the_shared_files_agree() -> None:
    schema = spec.load("result.schema")
    statuses = schema["properties"]["moves"]["properties"]["statuses"]["items"]["enum"]
    assert tuple(statuses) == spec.statuses()
    levels = schema["properties"]["problems"]["items"]["properties"]["level"]["enum"]
    assert levels == list(spec.load("checks")["levels"])
    names = spec.load("mapping.schema")["properties"]["columns"]["propertyNames"]["enum"]
    assert names == list(spec.columns())
