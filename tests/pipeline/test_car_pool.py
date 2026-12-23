"""A small pool worked out by hand. Each loan shows one known problem in the filings."""

import datetime as dt
from typing import Any

import polars as pl
import pytest

from pipeline.car_file import FACTS, MONTHLY
from pipeline.car_pool import DEFAULT, GONE, PAID, REMOVED, Filing, Pool, clean_pool
from pipeline.check_cars import inside_checks, verdicts

KINDS = {"number": pl.Float64(), "month": pl.Date(), "yes_no": pl.Boolean(), "text": pl.String()}
SCHEMA = {"id": pl.String(), "month": pl.Date()} | {
    name: KINDS[kind] for name, kind in (FACTS | MONTHLY).values()
}
MONTHS = [dt.date(2023, month, 1) for month in (1, 2, 3, 4)]


def loans(month: dt.date, *rows: dict[str, Any]) -> pl.DataFrame:
    return pl.DataFrame([{"month": month} | row for row in rows], schema=SCHEMA)


def open_loan(name: str, opening: float, principal: float, **more: Any) -> dict[str, Any]:
    paid = {"paid": principal + 10, "interest": 10.0} if principal else {"paid": 0.0}
    row = {"id": name, "opening": opening, "balance": opening - principal, "principal": principal}
    return row | {"days_late": 0.0, "scheduled": 110.0, "score": 700.0} | paid | more


def filing(number: int, table: pl.DataFrame) -> Filing:
    return Filing(f"0000000001230000{number:02d}", None, table)


@pytest.fixture(scope="module")
def pool() -> Pool:
    jan, feb, mar, apr = MONTHS
    sold = {"balance": 0.0, "ended": 4.0}
    return clean_pool(
        [
            filing(
                1,
                loans(
                    jan,
                    open_loan("GOOD", 1000, 100),
                    open_loan("BAD", 2000, 0, days_late=95.0),
                    open_loan("NOT SOLD", 500, 100),
                    open_loan("EMPTY", 900, 100),
                    open_loan("QUIET", 300, 100),
                    open_loan("BACK", 700, 100),
                ),
            ),
            # February was filed twice. The second file corrects the first.
            filing(2, loans(feb, open_loan("GOOD", 900, 1))),
            filing(
                3,
                loans(
                    feb,
                    open_loan("GOOD", 900, 100),
                    open_loan("BAD", 2000, 0, charged_off=2000.0, **sold),
                    open_loan("EMPTY", 800, 0, **sold),
                    open_loan("QUIET", 200, 100),
                    open_loan("BACK", 600, 0, balance=0.0, ended=3.0),
                ),
            ),
            filing(
                4,
                loans(
                    mar,
                    open_loan("GOOD", 800, 800, ended=1.0),
                    # The same charge-off again, and money that came back with a minus sign.
                    open_loan("BAD", 0, 0, charged_off=2000.0, recovered=-300.0, **sold),
                    open_loan("LATER", 100, 0),
                ),
            ),
            filing(5, loans(apr, open_loan("LATER", 100, 50))),
        ]
    )


def test_each_loan_ends_for_the_right_reason(pool: Pool) -> None:
    ends = pool.months.filter(pl.col("left").is_not_null()).sort("loan", "month")
    names = ["BACK", "BAD", "EMPTY", "GOOD", "LATER", "QUIET"]
    found = {names[row["loan"]]: (row["month"], row["left"]) for row in ends.to_dicts()}
    assert found == {
        "BACK": (MONTHS[1], REMOVED),
        "BAD": (MONTHS[1], DEFAULT),
        "EMPTY": (MONTHS[1], DEFAULT),
        "GOOD": (MONTHS[2], PAID),
        "QUIET": (MONTHS[1], GONE),
    }


def test_charge_offs_are_counted_once_and_missing_ones_are_worked_out(pool: Pool) -> None:
    by_month = dict(pool.totals.select("month", "charged_off").rows())
    # 2,000 for BAD, and 800 that the lender left empty for EMPTY.
    assert by_month == {MONTHS[0]: 0, MONTHS[1]: 2800, MONTHS[2]: 0, MONTHS[3]: 0}
    assert pool.notes["repeated_charge_offs"] == 2000
    assert pool.notes["worked_out_charge_offs"] == 1
    assert pool.notes["worked_out_charge_off_amount"] == 800


def test_recoveries_have_a_plus_sign_and_are_empty_when_not_known(pool: Pool) -> None:
    assert pool.notes["recoveries_were_negative"] == 1
    months = pool.months.filter(pl.col("loan") == 1).sort("month")
    assert months["recovered"].to_list() == [None, None, 300_00]


def test_the_notes_say_what_was_changed(pool: Pool) -> None:
    assert pool.notes["corrected_months"] == 1
    assert pool.notes["never_in_pool"] == 1
    assert pool.notes["gone_loans"] == 1
    assert pool.notes["missing_months"] == []


def test_the_lenders_loan_ids_are_not_kept(pool: Pool) -> None:
    for table in (pool.facts, pool.months, pool.totals, pool.moves):
        assert "id" not in table.columns
    assert pool.facts["loan"].to_list() == [0, 1, 2, 3, 4, 5]


def test_the_draft_with_the_loans_of_the_next_month_is_used() -> None:
    jan, feb, *_ = MONTHS
    drafts = [
        ["A", "B", "C", "D"],  # too many loans
        ["A", "B"],  # the real pool
        ["A", "C", "D"],  # another draft, filed last
    ]
    files = [
        filing(k, loans(jan, *(open_loan(name, 1000, 100) for name in names)))
        for k, names in enumerate(drafts)
    ]
    files.append(filing(9, loans(feb, open_loan("A", 900, 100), open_loan("B", 900, 100))))
    pool = clean_pool(files)
    assert pool.facts.height == 2
    assert pool.totals["open_loans"].to_list() == [2, 2]
    assert pool.totals["accession"][0].endswith("01")


def test_a_loan_stays_late_when_the_lender_stops_counting_days() -> None:
    jan, feb, mar, _ = MONTHS
    taken = {"days_late": None, "repossessed": True}
    rest = [{"id": f"R{k}"} for k in range(4)]
    pool = clean_pool(
        [
            filing(1, loans(jan, open_loan("A", 100, 0, days_late=46.0), open_loan("B", 100, 0))),
            filing(
                2,
                loans(
                    feb,
                    open_loan("A", 100, 0, **taken),
                    open_loan("B", 100, 0, days_late=None),
                    *(open_loan(row["id"], 100, 0) for row in rest),
                ),
            ),
            filing(3, loans(mar, open_loan("A", 100, 0, **taken), open_loan("B", 100, 0))),
        ]
    )
    days = pool.months.sort("loan", "month").group_by("loan", maintain_order=True).agg("days_late")
    assert days["days_late"].to_list()[:2] == [[46, 77, 105], [0, 0, 0]]
    assert pool.notes["days_late_worked_out"] == 3


def test_an_adjustment_that_does_not_change_the_balance_is_left_out() -> None:
    jan, feb, *_ = MONTHS
    pool = clean_pool(
        [
            filing(1, loans(jan, open_loan("A", 1000, 100, adjustment=300.0))),
            filing(2, loans(feb, open_loan("A", 900, 100, adjustment=300.0))),
        ]
    )
    assert pool.notes["adjustment_left_out"] == 1
    assert pool.totals["gap"].to_list() == [0, 0]


def test_a_loan_that_vanishes_counts_as_paid_unless_it_was_very_late() -> None:
    jan, feb, mar, _ = MONTHS
    pool = clean_pool(
        [
            filing(
                1,
                loans(
                    jan,
                    open_loan("A", 1000, 100),
                    open_loan("B", 700, 0),
                    open_loan("C", 500, 0, days_late=100.0),
                ),
            ),
            filing(
                2,
                loans(
                    feb,
                    open_loan("A", 900, 100),
                    open_loan("B", 700, 0),
                    open_loan("C", 500, 0, days_late=130.0),
                ),
            ),
            filing(3, loans(mar, open_loan("A", 800, 100))),
        ]
    )
    march = pool.totals.row(2, named=True)
    assert (march["gone_paid_loans"], march["gone_paid"]) == (1, 700)
    assert (march["gone_lost_loans"], march["gone_lost"]) == (1, 500)
    moves = pool.moves.filter(pl.col("month") == mar).select("status", "paid", "charged_off")
    assert moves.rows() == [(0, 110_00, 0), (6, 700_00, 0), (5, 0, 500_00)]


def test_the_facts_hold_the_day_the_loan_should_end() -> None:
    jan, feb, *_ = MONTHS
    due = dt.date(2027, 5, 1)
    tables = [
        loans(jan, open_loan("A", 1000, 100, end=due)),
        loans(feb, open_loan("A", 900, 900, end=due, ended=1.0)),
    ]
    pool = clean_pool([filing(k, table) for k, table in enumerate(tables)])
    assert pool.facts["end"].to_list() == [due]
    assert pool.months["left"].to_list() == [None, PAID]


def test_the_open_loans_are_counted_by_status(pool: Pool) -> None:
    january = pool.totals.row(0, named=True)
    assert [january[f"loans_{k}"] for k in range(5)] == [4, 0, 0, 1, 0]
    assert january["balance_3"] == 2000
    assert sum(january[f"balance_{k}"] for k in range(5)) == january["balance"]


def test_the_moves_are_counted_with_their_money(pool: Pool) -> None:
    moves = {
        (row["month"].month, row["before"], row["status"]): (row["loans"], row["owed"])
        for row in pool.moves.to_dicts()
    }
    assert moves == {
        (2, 0, 0): (2, 900_00 + 200_00),
        (2, 0, 5): (1, 800_00),
        (2, 3, 5): (1, 2000_00),
        (3, 0, 6): (2, 800_00 + 100_00),
        (4, 0, 0): (1, 100_00),
    }


def test_months_after_a_missing_month_are_marked() -> None:
    jan, _, mar, apr = MONTHS
    pool = clean_pool(
        [
            filing(1, loans(jan, open_loan("A", 1000, 100), open_loan("B", 500, 0))),
            filing(2, loans(mar, open_loan("A", 800, 100), open_loan("B", 500, 0))),
            filing(3, loans(apr, open_loan("A", 700, 100), open_loan("B", 500, 0))),
        ]
    )
    assert pool.notes["missing_months"] == ["2023-02"]
    assert pool.totals["follows"].to_list() == [False, False, True]
    # No move is counted across the missing month.
    assert pool.moves["month"].unique().to_list() == [apr]
    inside = inside_checks(pool.totals.with_columns(cik=pl.lit(7)))
    assert inside.rows() == [(7, 1, 1, 1, 0.0)]


def test_a_pool_is_used_only_if_its_numbers_add_up(pool: Pool) -> None:
    totals = pl.concat([pool.totals.with_columns(cik=pl.lit(7))] * 4)
    good = totals.with_columns(jump=pl.lit(0.0), gap=pl.lit(0.0), gone_paid_loans=pl.lit(0))
    bad = good.with_columns(jump=pl.col("opening"), gap=pl.col("opening"))
    entry = verdicts(inside_checks(good), None)["7"]
    assert entry["use"]
    assert entry["months_compared_with_lender"] == 0
    assert verdicts(inside_checks(bad), None)["7"]["reasons"] == [
        "the balance does not carry over from month to month",
        "payments and charge-offs do not explain the balance",
    ]
    lender = pl.DataFrame({"cik": [7, 7], "matches": [True, False]})
    assert not verdicts(inside_checks(good), lender)["7"]["use"]


def _book(month: dt.date, names: str, balance: float, **more: Any) -> pl.DataFrame:
    """Ten loans with different scores. Each pays 100 in a month."""
    facts = {"start": dt.date(2022, 1, 1), "amount": 1500.0} | more
    return loans(
        month,
        *(open_loan(f"{names}{k}", balance + k, 100, score=600.0 + k, **facts) for k in range(10)),
    )


def test_a_loan_with_a_new_number_is_the_same_loan() -> None:
    jan, feb, mar, apr = MONTHS
    # All numbers change in February, and again in April.
    parts = [(jan, "A", 1000), (feb, "B", 900), (mar, "B", 800), (apr, "C", 700)]
    found = clean_pool([filing(n, _book(m, name, b)) for n, (m, name, b) in enumerate(parts)])
    assert found.notes["new_numbers"] == 20
    assert found.facts.height == 10
    assert found.months.height == 40
    assert found.totals["gone_paid"].sum() == 0


def test_numbers_that_change_for_one_month_only() -> None:
    parts = zip(MONTHS, "ABAA", (1000, 900, 800, 700), strict=True)
    found = clean_pool([filing(n, _book(m, name, b)) for n, (m, name, b) in enumerate(parts)])
    assert found.notes["new_numbers"] == 10
    assert found.facts.height == 10


def test_a_file_of_another_pool_is_left_out() -> None:
    jan, feb, mar, apr = MONTHS
    books = [
        _book(jan, "A", 1000),
        _book(feb, "X", 300, term=24.0),
        _book(mar, "A", 800),
        _book(apr, "A", 700),
    ]
    found = clean_pool([filing(n, book) for n, book in enumerate(books)])
    assert found.notes["files_of_another_pool"] == ["2023-02"]
    assert found.notes["missing_months"] == ["2023-02"]
    assert found.facts.height == 10
    assert found.totals["gone_paid"].sum() == 0


def test_loans_that_look_alike_are_not_linked() -> None:
    jan, feb, mar, _ = MONTHS
    same = {"start": dt.date(2022, 1, 1), "amount": 900.0}
    twins = [open_loan(f"T{k}", 500, 100, **same) for k in range(2)]
    new = [open_loan(f"U{k}", 400, 100, **same) for k in range(2)]
    books = [
        pl.concat([_book(jan, "A", 1000), loans(jan, *twins)]),
        pl.concat([_book(feb, "B", 900), loans(feb, *new)]),
        _book(mar, "B", 800),
    ]
    found = clean_pool([filing(n, book) for n, book in enumerate(books)])
    assert found.notes["new_numbers"] == 10
    # The two old numbers were only in the first file, so those loans were never in the pool.
    assert found.facts.height == 12


def test_a_pool_whose_loans_vanish_at_once_is_not_used() -> None:
    parts = zip(MONTHS, "AABB", (1000, 900, 555, 455), strict=True)
    found = clean_pool([filing(n, _book(m, name, b)) for n, (m, name, b) in enumerate(parts)])
    totals = found.totals.with_columns(cik=pl.lit(5))
    reasons = verdicts(inside_checks(totals), None)["5"]["reasons"]
    assert "many loans are missing from one month to the next" in reasons
