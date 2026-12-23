"""Why a forecast changed: the causes add up, and each one names the right thing."""

import datetime as dt
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from rollcast.change import explain_change, explain_last_step
from rollcast.forecast import ForecastError, make_forecast
from rollcast.work import Opened, open_file

SAMPLES = Path("web/public/samples")
HEAD = "loan_id,snapshot_date,balance,days_late,interest_rate,scheduled_payment,months_left\n"
RESULTS: dict[str, Callable[[Any], float]] = {
    "cash": lambda r: sum(s["cash"]["value"] for s in r["scenarios"][0]["steps"]),
    "net_loss": lambda r: sum(s["net_loss"]["value"] for s in r["scenarios"][0]["steps"]),
    "provision": lambda r: r["provision"]["total"],
}


def _book(day: str, late: int, balance: float = 1000.0, count: int = 100) -> Opened:
    """One snapshot of equal loans, some of them late."""
    rows = [f"L{n},{day},{balance},{45 if n < late else 0},0.1,60,20\n" for n in range(count)]
    return open_file((HEAD + "".join(rows)).encode(), "book.csv")


def _causes(found: dict[str, Any], measure: str) -> dict[str, float]:
    change = next(c for c in found["changes"] if c["measure"] == measure)
    return {cause["id"]: cause["amount"] for cause in change["causes"]}


@pytest.mark.parametrize("path", sorted(SAMPLES.iterdir()), ids=lambda path: path.stem)
def test_the_causes_add_up_to_the_change_in_the_forecast(path: Path) -> None:
    checked = open_file(path).checked
    found = explain_last_step(checked)
    now = make_forecast(checked)
    for change in found["changes"]:
        assert change["now"] == pytest.approx(RESULTS[change["measure"]](now))
        added = sum(cause["amount"] for cause in change["causes"])
        assert added == pytest.approx(change["now"] - change["before"], abs=0.01)
        sizes = [round(abs(cause["amount"]), 2) for cause in change["causes"]]
        assert sizes == sorted(sizes, reverse=True)


def test_a_book_that_only_grows_has_one_cause() -> None:
    old, new = _book("2026-01-31", 10), _book("2026-01-31", 20, count=200)
    # The same day would be refused, so the older file gets an older date.
    old = open_file((HEAD + "".join(_lines(old, "2025-12-31"))).encode(), "book.csv")
    causes = _causes(explain_change(new.checked, old.checked), "cash")
    assert causes["size"] > 0
    assert abs(causes["lateness"]) < 1e-6 * causes["size"]
    assert abs(causes["loans"]) < 0.02 * causes["size"]


def _lines(opened: Opened, day: str) -> list[str]:
    loans = opened.checked.loans
    assert loans is not None
    return [
        f"{name},{day},{balance},{days},0.1,60,20\n"
        for name, balance, days in loans.select("loan_id", "balance", "days_late").iter_rows()
    ]


def test_more_late_loans_raise_the_losses_and_the_text_says_so() -> None:
    found = explain_change(_book("2026-02-28", 30).checked, _book("2026-01-31", 10).checked)
    causes = _causes(found, "net_loss")
    assert max(causes, key=lambda name: causes[name]) == "lateness"
    texts = [c["text"] for change in found["changes"][1:] for c in change["causes"]]
    assert "Of the money owed, 30.0% is 30 to 59 days late. It was 10.0%." in texts


def test_files_that_cannot_be_compared_are_refused() -> None:
    book = _book("2026-01-31", 10).checked
    with pytest.raises(ForecastError, match="earlier report date"):
        explain_change(book, book)
    with pytest.raises(ForecastError, match="only one snapshot"):
        explain_last_step(book)
    assert book.report_date == dt.date(2026, 1, 31)
