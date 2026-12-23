"""The monthly look for problems."""

import datetime as dt
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.monitor import (
    TITLE,
    Finding,
    accuracy,
    data_faults,
    drift,
    find_links,
    jobs,
    late_filings,
    links,
    tell,
)


def pool(cik: int, last_month: str, state: str = "live") -> dict[str, Any]:
    names = {"name": f"Pool {cik}", "lender": f"Lender {cik}", "reasons": ["a fault"]}
    return {"cik": cik, "last_month": last_month, "state": state} | names


def test_a_file_is_late_only_after_the_day_it_should_be_there() -> None:
    pools = [pool(1, "2027-01"), pool(2, "2026-12"), pool(3, "2020-01", "ended")]
    assert late_filings(pools, dt.date(2027, 2, 20)).ok
    late = late_filings(pools, dt.date(2027, 2, 26))
    assert late.ok is False
    assert "1 of 2" in late.text
    assert "Lender 2" in late.text


def test_only_new_faults_are_a_problem() -> None:
    now = [pool(1, "2027-01"), pool(2, "2027-01", "left out")]
    assert data_faults(now, now).ok
    found = data_faults(now, [pool(1, "2026-12"), pool(2, "2026-12")])
    assert found.ok is False
    assert "Pool 2: a fault" in found.text


def moves(late_share: float) -> pl.DataFrame:
    """Two years in which 4% of loans become late, and then a new share."""
    rows = []
    for number in range(24):
        share = late_share if number >= 20 else 0.04
        month = dt.date(2025 + number // 12, number % 12 + 1, 1)
        rows += [
            (1, month, 0, 0, round(10_000 * (1 - share))),
            (1, month, 0, 1, round(10_000 * share)),
        ]
    return pl.DataFrame(rows, schema=["cik", "month", "before", "status", "loans"], orient="row")


def test_a_large_change_in_how_loans_move_is_found() -> None:
    assert drift(moves(0.05), [1]).ok
    found = drift(moves(0.08), [1])
    assert found.ok is False
    assert "on time to 30 days late: 8.0% of loans, 4.0% then" in found.text
    assert drift(moves(0.05), []).ok is None


def quality(forecasts: int, error: float, inside: float) -> dict[str, Any]:
    return {
        "target": "net_losses",
        "horizon_in_months": 3,
        "forecasts": forecasts,
        "error_percent": error,
        "inside_range_percent": inside,
    }


def test_saved_forecasts_are_judged_when_there_are_enough() -> None:
    test = [quality(4000, 30.0, 80.0)]
    assert [f.ok for f in accuracy({"test": test, "saved": [quality(3, 90.0, 0.0)]})] == [None] * 2
    good = accuracy({"test": test, "saved": [quality(200, 35.0, 75.0)]})
    assert [f.ok for f in good] == [True, True]
    bad = accuracy({"test": test, "saved": [quality(200, 60.0, 40.0)]})
    assert [f.ok for f in bad] == [False, False]


def test_a_job_that_did_not_run_for_long_is_found() -> None:
    today = dt.date(2027, 2, 26)
    good: dict[str, dt.date | None] = {
        "load-cars.yml": today,
        "load-economy.yml": today,
        "learn.yml": today,
    }
    assert jobs(good, today).ok
    assert jobs(good | {"load-cars.yml": dt.date(2027, 1, 1)}, today).ok is False
    assert jobs(good | {"learn.yml": None}, today).ok is False


def test_links_are_found_and_only_missing_pages_count(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text("See [a](https://example.com/a). Or <https://example.com/b>, `https://x.org/c`")
    assert find_links([page]) == {
        "https://example.com/a",
        "https://example.com/b",
        "https://x.org/c",
    }
    assert links([page], lambda _: False).ok
    assert "https://x.org/c" in links([page], lambda link: "x.org" in link).text


def test_one_issue_is_open_while_something_is_wrong() -> None:
    calls: list[tuple[Any, ...]] = []
    issues: list[dict[str, Any]] = []

    def call(path: str, method: str = "GET", content: Any = None) -> Any:
        if method == "GET":
            return issues
        calls.append((method, path, content))
        return {}

    bad = [Finding("Accuracy", False, "too high"), Finding("Links", True, "fine")]
    tell(bad, call)
    assert calls == [("POST", "issues", {"title": TITLE, "body": "- **Accuracy**: too high"})]
    issues.append({"title": TITLE, "number": 4})
    calls.clear()
    tell(bad, call)
    assert [entry[:2] for entry in calls] == [("PATCH", "issues/4")]
    calls.clear()
    tell([Finding("Accuracy", True, "fine")], call)
    assert calls[-1] == ("PATCH", "issues/4", {"state": "closed"})
    issues.clear()
    calls.clear()
    tell([Finding("Accuracy", None, "not yet")], call)
    assert calls == []
