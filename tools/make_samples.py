"""Make the three sample loan files. No real loan is in them.

Every loan is invented with a fixed seed, so the files can be made again exactly.
The chances below are our own choices. They are not taken from any lender.
Each file also has a few mistakes on purpose, so the checks have something to show.
"""

import csv
import datetime as dt
import io
from dataclasses import dataclass, field
from pathlib import Path
from random import Random
from typing import Any

import xlsxwriter

FOLDER = Path(__file__).resolve().parent.parent / "web" / "public" / "samples"
Row = dict[str, Any]


@dataclass(frozen=True)
class Plan:
    """How one invented loan book behaves. All chances are for one step."""

    seed: int
    dates: list[dt.date]
    first_loans: int
    new_loans: int
    amounts: tuple[float, float]
    terms: tuple[int, ...]
    rates: tuple[float, float]
    steps_in_year: float
    step_days: int
    miss: float
    catch_up: float
    pay_one: float
    early_payoff: float
    write_off_after: int
    recovered: float
    products: tuple[str, ...] = ("",)
    regions: tuple[str, ...] = ("",)


@dataclass
class Loan:
    id: str
    start: int
    term: int
    amount: float
    rate: float
    payment: float
    score: int
    risk: float
    product: str
    region: str
    value: float
    due_day: int
    balance: float
    missed: int = 0
    paid_steps: int = 0
    extended: int = 0
    closed: str = ""
    written_off: float = 0.0
    rows_after_close: int = 0
    history: list[Row] = field(default_factory=list)


def payment_for(amount: float, rate: float, steps: int) -> float:
    """The level payment that pays off an amount in a number of steps."""
    return round(amount * rate / (1 - (1 + rate) ** -steps), 2) if rate else amount / steps


def _new_loan(plan: Plan, draw: Random, number: int, start: int) -> Loan:
    low, high = plan.amounts
    amount = round(low * (high / low) ** draw.random(), -1)
    score = min(850, max(450, round(690 + 75 * (draw.random() + draw.random() - 1) * 2)))
    risk = 2.0 ** ((690 - score) / 50)
    rate = plan.rates[0] + (plan.rates[1] - plan.rates[0]) * (850 - score) / 400
    rate = round(rate, 4)
    term = plan.terms[int(draw.random() * len(plan.terms))]
    return Loan(
        id=f"SAMPLE-{number:05d}",
        start=start,
        term=term,
        amount=amount,
        rate=rate,
        payment=payment_for(amount, rate / plan.steps_in_year, term),
        score=score,
        risk=risk,
        product=plan.products[int(draw.random() * len(plan.products))],
        region=plan.regions[int(draw.random() * len(plan.regions))],
        value=round(amount * (0.8 + 0.5 * draw.random()), -2),
        due_day=int(draw.random() * plan.step_days),
        balance=amount,
    )


def _step(plan: Plan, draw: Random, loan: Loan) -> tuple[float, float, float, int]:
    """Move a loan by one step. Return paid, written off, recovered and payments extended."""
    if loan.closed == "Written off":
        back = loan.written_off * plan.recovered * draw.random() / 3
        return 0.0, 0.0, round(back, 2) if draw.random() < 0.5 else 0.0, 0
    interest = loan.balance * loan.rate / plan.steps_in_year
    luck = draw.random()
    payments, extended = 0, 0
    if loan.missed == 0:
        if luck < plan.miss * loan.risk:
            loan.missed = 1
        elif luck > 1 - plan.early_payoff:
            payments = 10_000
        else:
            payments = 1
    elif luck < plan.catch_up / loan.risk**0.5:
        payments, loan.missed = loan.missed + 1, 0
    elif luck < plan.catch_up + plan.pay_one:
        payments = 1
    elif luck > 0.98 and loan.extended == 0:
        # The missed payments move to the end, so the loan looks on time again.
        extended, loan.extended, loan.missed = loan.missed, 1, 0
    else:
        loan.missed += 1
    if loan.missed >= plan.write_off_after:
        lost, loan.balance, loan.closed = round(loan.balance, 2), 0.0, "Written off"
        loan.written_off = lost
        return 0.0, lost, 0.0, 0
    paid = round(min(payments * loan.payment, loan.balance + interest), 2)
    if paid:
        loan.balance = round(loan.balance + interest - paid, 2)
    if loan.balance <= 0.01:
        loan.balance, loan.missed, loan.closed = 0.0, 0, "Paid off"
    return paid, 0.0, 0.0, extended


def simulate(plan: Plan) -> list[Row]:
    """Run an invented loan book and return one row for each loan and date."""
    draw = Random(plan.seed)  # noqa: S311 - this makes samples, not secrets
    loans = []
    for number in range(plan.first_loans):
        loan = _new_loan(plan, draw, number + 1, 0)
        age = int(draw.random() * 0.7 * loan.term)
        loan.start = -age
        for _ in range(age):
            _step(plan, draw, loan)
        if not loan.closed:
            loans.append(loan)
    rows: list[Row] = []
    number = plan.first_loans
    for now, day in enumerate(plan.dates):
        for loan in loans:
            if loan.rows_after_close >= (9 if loan.closed == "Written off" else 1):
                continue
            paid, lost, back, extended = (
                (0.0, 0.0, 0.0, 0) if loan.start == now else _step(plan, draw, loan)
            )
            loan.rows_after_close += bool(loan.closed)
            late = max(0, (loan.missed - 1) * plan.step_days + plan.step_days - loan.due_day)
            days = (now - loan.start) * plan.step_days
            start = _shift(plan.dates[0], loan.start, plan) if loan.start < 0 else day
            start = plan.dates[loan.start] if loan.start >= 0 else start
            rows.append(
                {
                    "loan": loan,
                    "id": loan.id,
                    "date": day,
                    "balance": loan.balance,
                    "late": min(late, days) if loan.missed else 0,
                    "start": start,
                    "end": _shift(start, loan.term + loan.extended, plan),
                    "status": loan.closed or "Active",
                    "paid": paid,
                    "lost": lost,
                    "back": back,
                    "extended": extended,
                }
            )
        for _ in range(plan.new_loans):
            number += 1
            loans.append(_new_loan(plan, draw, number, now + 1))
    return rows


def _shift(day: dt.date, steps: int, plan: Plan) -> dt.date:
    if plan.step_days == 7:
        return day + dt.timedelta(days=7 * steps)
    month = day.year * 12 + day.month + steps
    return dt.date(month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)


def month_ends(last: dt.date, count: int) -> list[dt.date]:
    """The last days of a number of months, up to the given one."""
    first = last.year * 12 + last.month
    ends = [first - back for back in range(count - 1, -1, -1)]
    return [dt.date(m // 12, m % 12 + 1, 1) - dt.timedelta(days=1) for m in ends]


CARS = Plan(
    seed=1,
    dates=month_ends(dt.date(2026, 11, 30), 18),
    first_loans=900,
    new_loans=20,
    amounts=(9_000, 48_000),
    terms=(36, 48, 60, 72),
    rates=(0.04, 0.22),
    steps_in_year=12,
    step_days=30,
    miss=0.022,
    catch_up=0.38,
    pay_one=0.2,
    early_payoff=0.012,
    write_off_after=5,
    recovered=0.35,
    regions=("TX", "CA", "FL", "GA", "OH", "NC", "AZ", "IL"),
)
BUSINESS = Plan(
    seed=2,
    dates=month_ends(dt.date(2026, 11, 30), 15),
    first_loans=420,
    new_loans=8,
    amounts=(10_000, 250_000),
    terms=(24, 36, 60, 84),
    rates=(0.05, 0.16),
    steps_in_year=12,
    step_days=30,
    miss=0.018,
    catch_up=0.32,
    pay_one=0.22,
    early_payoff=0.008,
    write_off_after=7,
    recovered=0.25,
    products=("Term loan", "Equipment loan", "Working capital"),
)
PERSONAL = Plan(
    seed=3,
    dates=[dt.date(2026, 11, 27) - dt.timedelta(days=7 * back) for back in range(29, -1, -1)],
    first_loans=520,
    new_loans=34,
    amounts=(800, 9_000),
    terms=(13, 26, 39),
    rates=(0.36, 0.6),
    steps_in_year=365.25 / 7,
    step_days=7,
    miss=0.03,
    catch_up=0.35,
    pay_one=0.2,
    early_payoff=0.006,
    write_off_after=9,
    recovered=0.12,
)


def car_file() -> bytes:
    """Monthly car loans in US dollars, as a CSV file with US dates."""
    us = "%m/%d/%Y"
    rows = []
    written_off: dict[str, float] = {}
    for r in simulate(CARS):
        loan: Loan = r["loan"]
        if r["lost"]:
            written_off[loan.id] = r["lost"]
        rows.append(
            {
                "Account Number": loan.id,
                "Report Date": r["date"].strftime(us),
                "Current Balance": f"{r['balance']:.2f}",
                "Days Past Due": r["late"],
                "Interest Rate": f"{loan.rate * 100:.2f}",
                "Monthly Payment": f"{loan.payment:.2f}",
                "Maturity Date": r["end"].strftime(us),
                "Origination Date": r["start"].strftime(us),
                "Amount Financed": f"{loan.amount:.0f}",
                "FICO Score": loan.score,
                "Vehicle Value": f"{loan.value:.0f}",
                "State": loan.region,
                "Loan Status": {"Written off": "Charged off"}.get(r["status"], r["status"]),
                "Payment Received": f"{r['paid']:.2f}",
                # Some systems repeat the charge-off in later months. A few loans do so here.
                "Charge-Off Amount": f"{written_off[loan.id]:.2f}"
                if loan.id in written_off and (r["lost"] or loan.id.endswith("7"))
                else "0.00",
                "Recovery Amount": f"{r['back']:.2f}",
                "Payments Extended": r["extended"],
            }
        )
    active = [i for i, r in enumerate(rows) if r["Loan Status"] == "Active"]
    rows[active[40]]["Interest Rate"] = ""
    paid_off = [r for r in rows if r["Loan Status"] == "Paid off"]
    paid_off[30]["Current Balance"] = "-12.50"
    rows[active[2500]]["Days Past Due"] = ""
    rows[active[4000]]["FICO Score"] = 0
    rows.insert(active[6000] + 1, dict(rows[active[6000]]))
    return _csv(rows, ",")


def personal_file() -> bytes:
    """Weekly personal loans in South African rand, with decimal commas and semicolons."""

    def comma(value: float, places: int = 2) -> str:
        return f"{value:.{places}f}".replace(".", ",")

    rows = []
    for r in simulate(PERSONAL):
        loan: Loan = r["loan"]
        rows.append(
            {
                "Loan Ref": loan.id,
                "Week Ending": r["date"].strftime("%d.%m.%Y"),
                "Amount Outstanding": comma(r["balance"]),
                "Days Overdue": r["late"],
                "Monthly Rate": comma(loan.rate / 12 * 100, 3),
                "Weekly Instalment": comma(loan.payment),
                "End Date": r["end"].strftime("%d.%m.%Y"),
                "Start Date": r["start"].strftime("%d.%m.%Y"),
                "Amount Lent": comma(loan.amount),
                "Currency": "ZAR",
                "Status": r["status"],
                "Amount Collected": comma(r["paid"]),
                "Written Off Amount": comma(r["lost"]),
                "Recoveries": comma(r["back"]),
            }
        )
    active = [i for i, r in enumerate(rows) if r["Status"] == "Active"]
    for place in (300, 2200, 5100):
        rows[active[place]]["End Date"] = ""
    rows[active[1500]]["Weekly Instalment"] = "tbc"
    return _csv(rows, ";")


def _csv(rows: list[Row], separator: str) -> bytes:
    text = io.StringIO()
    writer = csv.DictWriter(text, list(rows[0]), delimiter=separator, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode()


def business_rows() -> list[list[Any]]:
    """The cells of the business loan sheet, with a title above and a total below."""
    names = [
        "Contract No",
        "As Of Date",
        "Outstanding Balance",
        "Days In Arrears",
        "Annual Rate",
        "Instalment Amount",
        "Maturity Date",
        "Disbursement Date",
        "Loan Amount",
        "Security Value",
        "Product",
        "Currency",
        "Account Status",
        "Amount Received",
        "Written Off Amount",
        "Recoveries",
    ]
    rows: list[list[Any]] = []
    for r in simulate(BUSINESS):
        loan: Loan = r["loan"]
        rows.append(
            [
                loan.id,
                r["date"],
                r["balance"],
                r["late"],
                loan.rate,
                loan.payment,
                r["end"],
                r["start"],
                loan.amount,
                loan.value,
                loan.product,
                "EUR",
                r["status"],
                r["paid"],
                r["lost"],
                r["back"],
            ]
        )
    active = [i for i, row in enumerate(rows) if row[12] == "Active"]
    rows[active[700]][5] = None
    rows[active[1900]][7] = dt.date(2027, 6, 30)
    total: list[Any] = ["Total", None, round(sum(row[2] for row in rows), 2)]
    title = ["Sample business loans. Made by a script. These are not real loans."]
    return [title, [], names, *rows, total + [None] * (len(names) - 3)]


def business_file() -> bytes:
    """Monthly business loans in euros, as an Excel file."""
    data = io.BytesIO()
    book = xlsxwriter.Workbook(data, {"default_date_format": "dd/mm/yyyy"})
    book.set_properties({"title": "Sample loans", "created": dt.datetime(2026, 12, 1)})
    sheet = book.add_worksheet("Loans")
    for place, row in enumerate(business_rows()):
        sheet.write_row(place, 0, row)
    sheet.set_column(0, 15, 18)
    book.close()
    return data.getvalue()


FILES = {
    "sample-car-loans.csv": car_file,
    "sample-business-loans.xlsx": business_file,
    "sample-personal-loans.csv": personal_file,
}


def main() -> None:
    """Write the three files into the website folder."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, make in FILES.items():
        (FOLDER / name).write_bytes(make())
        print(f"{name}: {(FOLDER / name).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
