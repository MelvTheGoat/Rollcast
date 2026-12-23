import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from rollcast import spec
from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.reader import read_table

CASES: list[dict[str, Any]] = json.loads(Path("tests/cases/loans.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_case(case: dict[str, Any]) -> None:
    table = read_table(case["text"].encode(), "case.csv")
    guess = guess_mapping(table)
    typed = case.get("report_date")
    checked = check_loans(
        table,
        guess.mapping,
        report_date=dt.date.fromisoformat(typed) if typed else None,
        date_order_unclear=guess.date_order_unclear,
    )
    order = list(spec.checks())
    expected = sorted(case["problems"], key=lambda p: order.index(p[0]))
    assert [[p.check, p.count, p.rows] for p in checked.problems] == expected
    if any(spec.checks()[name].level == "stop" for name, *_ in expected):
        assert checked.loans is None
        return
    assert checked.loans is not None
    assert checked.settings["time_step"] == case.get("time_step", "month")
    if "loans" in case:
        found = checked.loans.to_dicts()
        assert len(found) == len(case["loans"])
        for row, wanted in zip(found, case["loans"], strict=True):
            for name, value in wanted.items():
                actual = row[name].isoformat() if isinstance(row[name], dt.date) else row[name]
                assert actual == (
                    pytest.approx(value, abs=1e-6) if isinstance(value, float) else value
                ), name


def test_every_check_has_a_case() -> None:
    covered = {problem[0] for case in CASES for problem in case["problems"]}
    assert covered == set(spec.checks())
