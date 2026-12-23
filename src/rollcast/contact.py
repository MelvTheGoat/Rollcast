"""Split the late loans into two random groups, and measure later if contact helped.

Nobody can tell from a loan file whether a call brings in money. A loan that pays after a call may
have paid anyway. So a random part of the late loans waits, and the two groups are compared later.
"""

import datetime as dt
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import polars as pl

CONTACT, WAIT = "contact", "wait"
FEWEST = 30  # loans in each group. With fewer, luck decides
COLUMNS = ("loan_id", "group", "days_late", "balance", "at_risk", "made", "seed")
_PRIME = 2**31 - 1


@dataclass(frozen=True)
class Member:
    """One loan of the test, as it was on the day of the split."""

    loan_id: str
    group: str
    days_late: float
    balance: float


class ContactError(ValueError):
    """The two groups cannot be compared, with the reason in plain words."""


def split(
    late_loans: Iterable[Mapping[str, Any]], made: str, seed: int, one_in: int
) -> list[dict[str, Any]]:
    """Let one loan in each few wait, picked at random.

    The list is ranked by money at risk. It is cut into blocks of `one_in` neighbours, and one of
    each block waits. So both groups hold large and small risks alike.
    """
    if not 2 <= one_in <= 20:
        raise ContactError("Between 1 in 2 and 1 in 20 loans can wait.")
    if not 1 <= seed < _PRIME:
        raise ContactError(f"The seed must lie between 1 and {_PRIME - 1}.")
    state, waits, rows = seed, 0, []
    for place, loan in enumerate(late_loans):
        if place % one_in == 0:
            state = state * 16807 % _PRIME
            waits = place + math.floor(state / _PRIME * one_in)
        rows.append(
            {
                "loan_id": loan["loan_id"],
                "group": WAIT if place == waits else CONTACT,
                "days_late": loan["days_late"],
                "balance": loan["balance"],
                "at_risk": loan["at_risk"],
                # As text, so that a spreadsheet does not write the date in its own way.
                "made": f"split on {made}",
                "seed": seed,
            }
        )
    return rows


def outcomes(
    members: list[Member], made: dt.date, loans: pl.DataFrame, gone_days: float
) -> list[tuple[float, bool]]:
    """What each loan paid since the split, and whether it went into default."""
    later = loans.filter(pl.col("snapshot_date") > made).sort("snapshot_date")
    if not later.height:
        raise ContactError(f"The loan file has no snapshot after {made}, the day of the split.")
    wanted = later.filter(pl.col("loan_id").is_in([member.loan_id for member in members]))
    paid = pl.col("amount_paid")
    found = {
        row[0]: row[1:]
        for row in wanted.group_by("loan_id", maintain_order=True)
        .agg(
            paid.sum(),
            paid.is_not_null().any().alias("has_paid"),
            pl.col("balance").last(),
            pl.max_horizontal(
                pl.col("status").eq("default").any(),
                pl.col("next_status").last().eq("default").fill_null(False),
            ).alias("failed"),
            pl.max_horizontal(
                pl.col("status").last().eq("paid_off"),
                pl.col("next_status").last().eq("paid_off").fill_null(False),
            ).alias("closed"),
        )
        .iter_rows()
    }
    results = []
    for member in members:
        if member.loan_id not in found:
            # The loan left the file before the next snapshot.
            failed = member.days_late >= gone_days
            results.append((0.0 if failed else member.balance, failed))
            continue
        amount, has_paid, left, failed, closed = found[member.loan_id]
        left = 0.0 if left is None else float(left)
        if has_paid:
            total = float(amount) + (left if closed and not failed else 0.0)
        elif failed:
            total = 0.0
        else:
            total = max(0.0, member.balance - (0.0 if closed else left))
        results.append((total, bool(failed)))
    return results


def compare(members: list[Member], results: list[tuple[float, bool]]) -> dict[str, Any]:
    """Money paid and defaults in each group, and how sure the difference is."""
    paid: dict[str, list[float]] = {CONTACT: [], WAIT: []}
    failed: dict[str, list[float]] = {CONTACT: [], WAIT: []}
    owed = {CONTACT: 0.0, WAIT: 0.0}
    for member, (amount, has_failed) in zip(members, results, strict=True):
        paid[member.group].append(amount)
        failed[member.group].append(float(has_failed))
        owed[member.group] += member.balance
    answer = {"paid": _difference(paid), "defaults": _difference(failed)}
    contact, wait = len(paid[CONTACT]), len(paid[WAIT])
    if min(contact, wait) < FEWEST:
        verdict = "too_few"
    elif answer["paid"]["low"] > 0:
        verdict = "helps"
    elif answer["paid"]["high"] < 0:
        verdict = "hurts"
    else:
        verdict = "not_clear"
    return {
        "verdict": verdict,
        "contact_loans": contact,
        "wait_loans": wait,
        "contact_balance": owed[CONTACT],
        "wait_balance": owed[WAIT],
        "total_gain": answer["paid"]["difference"] * contact,
        **answer,
    }


def _difference(values: dict[str, list[float]]) -> dict[str, float]:
    """The mean of each group and the difference, with a range that holds it 19 times out of 20."""
    (mean, error), (other, other_error) = (_mean_and_error(values[g]) for g in (CONTACT, WAIT))
    width = 1.96 * math.sqrt(error**2 + other_error**2)
    gain = mean - other
    return {
        "contact": mean,
        "wait": other,
        "difference": gain,
        "low": gain - width,
        "high": gain + width,
    }


def _mean_and_error(values: list[float]) -> tuple[float, float]:
    """The mean, and how far it may be off by luck (one standard error)."""
    count = len(values)
    if not count:
        return 0.0, 0.0
    mean = sum(values) / count
    if count == 1:
        return mean, 0.0
    spread = sum((value - mean) ** 2 for value in values) / (count - 1)
    return mean, math.sqrt(spread / count)


def measure(
    members: list[Member], made: dt.date, loans: pl.DataFrame, gone_days: float
) -> dict[str, Any]:
    """Compare the two groups with a loan file from a later month."""
    last = loans["snapshot_date"].max()
    results = outcomes(members, made, loans, gone_days)
    return {"made": str(made), "until": str(last), **compare(members, results)}


def read_groups(rows: Iterable[Mapping[str, Any]]) -> tuple[list[Member], dt.date]:
    """The groups from the file that was saved on the day of the split."""
    members, days = [], set()
    for row in rows:
        try:
            group = str(row["group"]).strip().lower()
            if group not in (CONTACT, WAIT):
                raise ValueError(group)
            loan_id = str(row["loan_id"]).strip()
            if loan_id.startswith("'"):
                loan_id = loan_id[1:]  # the CSV adds it so a spreadsheet does not run the text
            members.append(Member(loan_id, group, float(row["days_late"]), float(row["balance"])))
            day = re.search(r"\d{4}-\d\d-\d\d", str(row["made"]))
            days.add(dt.date.fromisoformat(day[0] if day else ""))
        except (KeyError, ValueError, TypeError) as error:
            raise ContactError(
                "This is not a groups file from Rollcast. It needs the columns "
                "loan_id, group, days_late, balance and made."
            ) from error
    if not members or len(days) != 1:
        raise ContactError("The groups file must hold the loans of one split.")
    if len({member.loan_id for member in members}) < len(members):
        raise ContactError("A loan is in the groups file twice.")
    return members, days.pop()
