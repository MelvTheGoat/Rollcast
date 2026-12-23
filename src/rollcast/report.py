"""A report as one web page with no scripts, ready to print."""

from html import escape

from rollcast.result import Result
from rollcast.work import GROUPS

STYLE = """
body { font: 15px/1.5 system-ui, sans-serif; color: #1b1f24; max-width: 60rem; margin: 2rem auto; }
h1 { font-size: 1.6rem; } h2 { font-size: 1.15rem; margin-top: 2rem; }
table { border-collapse: collapse; width: 100%; font-size: 0.9rem; }
th, td { padding: 0.3rem 0.6rem; border-bottom: 1px solid #d5dae0; text-align: right; }
th:first-child, td:first-child { text-align: left; }
.text td, .text th { text-align: left; }
@media print { h2 { break-after: avoid; } tr { break-inside: avoid; } body { margin: 0; } }
"""
LATE_SHOWN = 50


def _table(header: list[str], rows: list[list[str]], kind: str = "") -> str:
    top = "".join(f'<th scope="col">{escape(cell)}</th>' for cell in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>\n" for row in rows
    )
    return f'<table class="{kind}"><thead><tr>{top}</tr></thead>\n<tbody>{body}</tbody></table>'


def _money(value: float) -> str:
    return f"{value:,.0f}"


def _with_range(entry: dict[str, float | None]) -> str:
    text = _money(entry["value"] or 0.0)
    if entry["low"] is None or entry["high"] is None:
        return text
    return f"{text} ({_money(entry['low'])} to {_money(entry['high'])})"


def make_report(result: Result) -> str:
    """The whole result for a reader who was not there when it was made."""
    book, settings, provision = result["book"], result["settings"], result["provision"]
    currency = f" {book['currency']}" if book["currency"] else ""
    parts = [
        f"<h1>Loan forecast from {escape(book['report_date'])}</h1>",
        f"<p>{book['loans']:,} open loans, {_money(book['balance'])}{escape(currency)} owed. "
        f"History: {book['snapshots']} snapshots. Made with Rollcast "
        f"{escape(result['rollcast_version'])}. This is a forecast, not financial or accounting "
        "advice.</p>",
    ]
    if result["warnings"]:
        items = "".join(f"<li>{escape(line)}</li>" for line in result["warnings"])
        parts.append(f"<h2>Please read first</h2><ul>{items}</ul>")
    for asked, scenario in zip(settings["scenarios"], result["scenarios"], strict=True):
        rows = [
            [
                step["date"],
                _with_range(step["cash"]),
                _with_range(step["defaults"]),
                _with_range(step["net_loss"]),
                _money(step["balance"]),
            ]
            for step in scenario["steps"]
        ]
        head = ["Date", "Cash", "Defaults", "Net loss", "Balance"]
        parts += [f"<h2>Scenario: {escape(asked['label'])}</h2>", _table(head, rows)]
    groups = [
        [GROUPS[g["id"]], f"{g['loans']:,}", _money(g["balance"]), _money(g["provision"])]
        for g in provision["groups"]
    ]
    groups.append(["Total", "", "", _money(provision["total"])])
    style = {"ifrs9": "IFRS 9", "cecl": "CECL"}[provision["style"]]
    parts += [
        f"<h2>Provision, {style} style</h2>",
        _table(["Group", "Loans", "Balance", "Provision"], groups),
    ]
    if test := result["backtest"]:
        names = {"cash": "Cash", "defaults": "Defaults", "net_loss": "Net loss"}
        rows = [
            [
                f"{row['date']}, {names[row['measure']].lower()}",
                *(_money(row[name]) for name in ("forecast", "actual", "simple_method")),
            ]
            for row in test["rows"]
        ]
        parts += [
            f"<h2>Test on your past: the last {test['hidden_steps']} steps</h2>",
            _table(["Step", "Forecast", "Real", "Simple method"], rows),
        ]
    if late := result["late_loans"]:
        rows = [
            [
                loan["loan_id"],
                f"{loan['days_late']:.0f}",
                _money(loan["balance"]),
                _money(loan["at_risk"]),
                " ".join(loan["reasons"]),
            ]
            for loan in late[:LATE_SHOWN]
        ]
        title = (
            f"Late loans, most money at risk first ({min(len(late), LATE_SHOWN)} of {len(late)})"
        )
        head = ["Loan ID", "Days late", "Balance", "At risk", "Reasons"]
        parts += [f"<h2>{title}</h2>", _table(head, rows, "text")]
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>Loan forecast from {escape(book['report_date'])}</title>"
        f"<style>{STYLE}</style></head><body>\n" + "\n".join(parts) + "\n</body></html>\n"
    )
