"""Rules that must hold for any file, however messy."""

import polars as pl
from hypothesis import given, settings
from hypothesis import strategies as st

from rollcast import spec
from rollcast.loans import check_loans
from rollcast.mapping import Mapping
from rollcast.reader import read_table

HEADER = "id,date,balance,late,rate,payment,end,status,off"
COLUMNS = {
    "loan_id": "id",
    "snapshot_date": "date",
    "balance": "balance",
    "days_late": "late",
    "interest_rate": "rate",
    "scheduled_payment": "payment",
    "end_date": "end",
    "lender_status": "status",
    "charged_off_amount": "off",
}
CELLS = [
    st.sampled_from(["A", "B", "C", "D", "", "Total"]),
    st.sampled_from(["2024-01-31", "2024-02-29", "2024-03-31", "2024-05-31", "", "soon"]),
    st.sampled_from(["1000", "950.5", "0", "-5", "", "x", "(20)"]),
    st.sampled_from(["0", "15", "31-60", "95", "200", "-2", "", "x"]),
    st.sampled_from(["12", "0", "-1", "5000", "", "9.5%"]),
    st.sampled_from(["100", "0", "", "1", "x"]),
    st.sampled_from(["2024-12-31", "2023-01-31", "", "x"]),
    st.sampled_from(["", "active", "paid off", "charged off", "odd"]),
    st.sampled_from(["", "0", "500"]),
]


@settings(max_examples=150, deadline=None)
@given(st.lists(st.tuples(*CELLS), max_size=12))
def test_a_messy_file_gives_clean_loans_or_a_clear_stop(rows: list[tuple[str, ...]]) -> None:
    text = "\n".join([HEADER, *(",".join(row) for row in rows)]) + "\n"
    checked = check_loans(read_table(text.encode(), "x.csv"), Mapping(COLUMNS))
    stopped = any(problem.level == "stop" for problem in checked.problems)
    assert stopped == (checked.loans is None)
    for problem in checked.problems:
        assert problem.count == len(problem.rows) or not problem.rows
        assert all(2 <= row <= len(rows) + 1 for row in problem.rows)
        assert problem.balance >= 0
    if checked.loans is None:
        return
    loans = checked.loans
    assert loans.select("loan_id", "period").is_unique().all()
    assert loans["status"].is_in(spec.statuses()).all()
    needed = ["balance", "days_late", "interest_rate", "scheduled_payment"]
    for column in needed:
        assert loans[column].is_finite().all(), column
        assert (loans[column] >= 0).all(), column
    still_open = loans.filter(~pl.col("status").is_in(["default", "paid_off"]))
    assert (still_open["balance"] > 0).all()
    assert (still_open["scheduled_payment"] > 0).all()
    assert (still_open["steps_left"] >= 1).all()
    after_default = loans.filter(pl.col("status") == "default")["next_status"].drop_nulls()
    assert (after_default == "default").all()
    left_out = {row for p in checked.problems if p.level == "left_out" for row in p.rows}
    assert left_out.isdisjoint(loans["__row"].to_list())
