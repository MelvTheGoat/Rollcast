"""Make five messy loan files, to test what the site does with files from real life.

Run: uv run python -m tools.make_messy_files

The loans are made up. Each file is untidy in its own way:

1. german.csv      semicolons, decimal commas, German names, old Windows letters
2. bank-export.csv a title above the table, totals below it, dollar signs, negative numbers in ( )
3. workbook.xlsx   the loans are on the second sheet, below a title, with real dates and text dates
4. broken.csv      double rows, empty IDs, impossible dates, words in number columns, names, phones
5. words-only.txt  tabs, 16-bit letters, no days late but words such as "30-59 Days Past Due"
"""

import datetime as dt
import sys
from pathlib import Path
from typing import Any

import numpy as np
import xlsxwriter

OUT = Path("web/tests/files")
LOANS = 60
MONTHS = 8
DAYS = (0, 34, 65, 96, 125)


def month_end(number: int) -> dt.date:
    year, month = divmod(2025 * 12 + 2 + number, 12)
    following = dt.date(year + (month == 11), (month + 1) % 12 + 1, 1)
    return following - dt.timedelta(days=1)


def loans(seed: int) -> list[dict[str, Any]]:
    """A small book. Some loans fall behind, some fail and some are paid off."""
    random = np.random.default_rng(seed)
    rows = []
    for number in range(LOANS):
        amount = float(random.integers(20, 200) * 100)
        term = int(random.choice([24, 36, 48]))
        rate = float(random.integers(60, 240)) / 1000
        payment = amount * rate / 12 / (1 - (1 + rate / 12) ** -term)
        age = int(random.integers(1, 12))
        balance = amount * (1 - 0.6 * age / term)
        late = 0
        for month in range(MONTHS):
            rows.append(
                {
                    "id": f"{4000 + number}",
                    "date": month_end(month),
                    "balance": round(balance, 2),
                    "days": DAYS[late],
                    "rate": rate,
                    "payment": round(payment, 2),
                    "left": term - age - month,
                    "amount": amount,
                }
            )
            luck = random.random()
            if late == 4:
                break
            if luck < (0.45 if late else 0.1):
                late += 1
            else:
                late = 0
                balance -= payment * 0.8
            if luck > 0.985:
                break
    return rows


def german(rows: list[dict[str, Any]]) -> bytes:
    def number(value: float) -> str:
        return f"{value:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")

    lines = [
        "Vertragsnummer;Stichtag;Restschuld;Tage im Verzug;Zinssatz;Monatliche Rate;Restlaufzeit"
    ]
    lines += [
        f"{r['id']};{r['date']:%d.%m.%Y};{number(r['balance'])} €;{r['days'] or ''};"
        f"{number(100 * r['rate'])} %;{number(r['payment'])};{r['left']}"
        for r in rows
    ]
    return ("\r\n".join(lines) + "\r\n").encode("cp1252")


def bank_export(rows: list[dict[str, Any]]) -> bytes:
    lines = [
        '"Consumer Loan Portfolio, detail",,,,,,,',
        "Run date: 11/03/2025 08:14,,,,,,,",
        ",,,,,,,",
        "Account Number,As Of Date,Principal Balance,DPD,Note Rate,P&I Payment,Remaining Term,Memo",
    ]
    for place, r in enumerate(rows):
        balance = f"${r['balance']:,.2f}"
        # Two borrowers paid too much, so the lender owes them a little.
        if place in (70, 71):
            balance = "($12.40)"
        lines.append(
            f'{r["id"]},{r["date"]:%m/%d/%Y},"{balance}",{r["days"]},{100 * r["rate"]:.2f}%,'
            f'"{r["payment"]:,.2f} ",{r["left"]},'
        )
    total = sum(r["balance"] for r in rows)
    lines += [",,,,,,,", f'Grand Total,,"${total:,.2f}",,,,,', "*** End of report ***,,,,,,,"]
    return ("\ufeff" + "\n".join(lines) + "\n").encode()


def workbook(rows: list[dict[str, Any]], path: Path) -> None:
    fixed = dt.datetime(2026, 1, 1, tzinfo=dt.UTC).replace(tzinfo=None)
    with xlsxwriter.Workbook(path) as book:
        book.set_properties({"created": fixed})
        cover = book.add_worksheet("Read me")
        cover.write(0, 0, "Loan tape for the board. See the next sheet.")
        sheet = book.add_worksheet("Tape")
        date, money = (book.add_format({"num_format": f}) for f in ("d mmm yyyy", "#,##0.00"))
        sheet.merge_range(0, 1, 0, 7, "Auto loans")
        names = ["Loan #", "Month End", "Current Bal.", "Days Past Due", "APR", "Pmt", "Mos. Left"]
        for column, name in enumerate([*names, "Orig. Amount"]):
            sheet.write(2, column + 1, name)
        for place, r in enumerate(rows):
            at = place + 3
            # Loan numbers are numbers in some rows and text in others.
            if place % 2:
                sheet.write_string(at, 1, r["id"])
            else:
                sheet.write_number(at, 1, int(r["id"]))
            if place % 3:
                sheet.write_datetime(at, 2, dt.datetime.combine(r["date"], dt.time()), date)
            else:
                sheet.write_string(at, 2, f"{r['date']:%Y-%m-%d}")
            sheet.write_number(at, 3, r["balance"], money)
            sheet.write_number(at, 4, r["days"])
            sheet.write_number(at, 5, r["rate"])
            sheet.write_formula(at, 6, f"=ROUND({r['payment']},2)", money, r["payment"])
            sheet.write_number(at, 7, r["left"])
            sheet.write_number(at, 8, r["amount"], money)
        sheet.write(len(rows) + 4, 1, "Total")
        last = len(rows) + 3
        sheet.write_formula(
            last + 1, 3, f"=SUM(D4:D{last})", money, sum(r["balance"] for r in rows)
        )


def broken(rows: list[dict[str, Any]]) -> bytes:
    names = "Loan ID,Borrower Name,Phone,Snapshot Date,Balance,Days Late,Interest Rate,Payment"
    lines = [f"{names},Months Left"]
    for place, r in enumerate(rows):
        cells = [
            r["id"], "Made Up", "555-0100", f"{r['date']:%Y-%m-%d}", f"{r['balance']:.2f}",
            str(r["days"]), f"{100 * r['rate']:.1f}", f"{r['payment']:.2f}", str(r["left"]),
        ]  # fmt: skip
        spoiled = {5: (0, ""), 17: (3, "2025-02-31"), 30: (4, "-150.00"), 41: (4, "n/a")}
        spoiled |= {52: (5, "unknown"), 63: (6, ""), 74: (8, "-3"), 85: (5, "-2"), 96: (6, "1450")}
        if place in spoiled:
            column, text = spoiled[place]
            cells[column] = text
        lines.append(",".join(cells))
        if place % 40 == 7:
            lines.append(",".join(cells))
        if place == 100:
            lines.append("")
    return "\n".join(lines).encode()


def words_only(rows: list[dict[str, Any]]) -> bytes:
    words = {0: "Current", 34: "30-59 Days Past Due", 65: "60-89 Days Past Due"}
    words |= {96: "90-119 Days Past Due", 125: "Charged Off"}
    lines = ["Acct\tReport Dt\tOutstanding\tLoan Status\tInt Rate\tInstallment\tMaturity"]
    for r in rows:
        ends = month_end((r["date"].year - 2025) * 12 + r["date"].month - 3 + r["left"])
        lines.append(
            f"{r['id']}\t{r['date']:%d-%b-%Y}\t{r['balance']:.2f}\t{words[r['days']]}\t"
            f"{r['rate']:.4f}\t{r['payment']:.2f}\t{ends:%d-%b-%Y}"
        )
    return "\r\n".join(lines).encode("utf-16")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "messy-german.csv").write_bytes(german(loans(1)))
    (OUT / "messy-bank-export.csv").write_bytes(bank_export(loans(2)))
    workbook(loans(3), OUT / "messy-workbook.xlsx")
    (OUT / "messy-broken.csv").write_bytes(broken(loans(4)))
    (OUT / "messy-words-only.txt").write_bytes(words_only(loans(5)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
