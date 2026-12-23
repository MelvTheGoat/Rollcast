"""The steps shared by the command line, the local API and the tools for AI assistants."""

import datetime as dt
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from rollcast import spec
from rollcast.built_in import BuiltIn
from rollcast.forecast import make_forecast
from rollcast.loans import CheckedLoans, check_loans
from rollcast.mapping import Mapping, guess_mapping
from rollcast.reader import read_table
from rollcast.result import Result
from rollcast.settings import Settings, merge_settings
from rollcast.values import percent

GROUPS = {"stage_1": "Stage 1", "stage_2": "Stage 2", "stage_3": "Stage 3", "all": "All loans"}


@dataclass(frozen=True)
class Opened:
    """A loan file that was read, matched to our columns and checked."""

    mapping: Mapping
    guessed: bool
    checked: CheckedLoans

    @property
    def can_forecast(self) -> bool:
        return self.checked.loans is not None

    def with_model(self, model: BuiltIn) -> "Opened":
        """Use a model that the user trained in place of the built-in one."""
        return replace(self, checked=replace(self.checked, own_model=model))

    def summary(self) -> dict[str, Any]:
        """What was found in the file, with no single loan in it."""
        checked, loans = self.checked, self.checked.loans
        newest = None if loans is None else loans.filter(loans["period"] == 0)
        return {
            "can_forecast": self.can_forecast,
            "report_date": checked.report_date.isoformat() if checked.report_date else None,
            "time_step": checked.settings["time_step"],
            "snapshots": checked.snapshots,
            "loans": 0 if newest is None else newest.height,
            "balance": 0.0 if newest is None else float(newest["balance"].sum()),
            "columns": self.mapping.columns,
            "options": self.mapping.options,
            "problems": [
                {**problem.as_dict(), **_words(problem.check)} for problem in checked.problems
            ],
        }


def _words(check: str) -> dict[str, str]:
    known = spec.checks()[check]
    return {"title": known.title, "action": known.action}


def open_file(
    source: Path | bytes,
    name: str | None = None,
    mapping: Mapping | None = None,
    changes: Settings | None = None,
    report_date: dt.date | None = None,
) -> Opened:
    """Read and check a loan file. `changes` holds only the settings that differ from the start."""
    table = read_table(source, name)
    unclear = False
    guessed = mapping is None
    if mapping is None:
        guess = guess_mapping(table)
        mapping, unclear = guess.mapping, guess.date_order_unclear
    if changes and "time_step" in changes:
        settings = merge_settings(changes)
        return Opened(mapping, guessed, check_loans(table, mapping, settings, report_date, unclear))
    # The dates in the file show if it is monthly or weekly.
    checked = check_loans(table, mapping, None, report_date, unclear)
    if changes:
        settings = merge_settings(changes, checked.settings["time_step"])
        checked = check_loans(table, mapping, settings, report_date, unclear)
    return Opened(mapping, guessed, checked)


def forecast(opened: Opened) -> Result:
    return make_forecast(opened.checked)


def check_text(opened: Opened) -> str:
    """The outcome of the checks as text for people."""
    found = opened.summary()
    lines = []
    if found["can_forecast"]:
        lines.append(
            f"{found['loans']:,} loans on {found['report_date']}, "
            f"{found['balance']:,.0f} owed, {found['snapshots']} "
            f"{'snapshot' if found['snapshots'] == 1 else 'snapshots'} ({found['time_step']}ly)."
        )
    else:
        lines.append("The file cannot be used yet. Fix the problems marked STOP.")
    for problem in found["problems"]:
        column = f" ({problem['detail'] or problem['column']})" if problem["column"] else ""
        mark = {"stop": "STOP", "left_out": "left out", "changed": "changed", "note": "note"}
        lines.append(f"  {mark[problem['level']]}: {problem['title']}{column}. {problem['action']}")
        if problem["rows"]:
            shown = ", ".join(str(row) for row in problem["rows"][:5])
            more = ", ..." if problem["count"] > 5 else ""
            lines.append(f"    {problem['count']:,} rows: {shown}{more}")
    if not found["problems"]:
        lines.append("No problems found.")
    return "\n".join(lines)


def forecast_text(result: Result) -> str:
    """The base scenario, one line for each step."""
    base = result["scenarios"][0]["steps"]
    head = f"{'Date':<12}{'Cash':>16}{'Defaults':>16}{'Net loss':>16}{'Balance':>18}"
    lines = [f"Scenario: {result['settings']['scenarios'][0]['label']}", head]
    for step in base:
        cells = (step["cash"]["value"], step["defaults"]["value"], step["net_loss"]["value"])
        lines.append(
            f"{step['date']:<12}"
            + "".join(f"{v:>16,.0f}" for v in cells)
            + f"{step['balance']:>18,.0f}"
        )
    total = [sum(step[name]["value"] for step in base) for name in ("cash", "defaults", "net_loss")]
    lines.append(f"{'Total':<12}" + "".join(f"{value:>16,.0f}" for value in total))
    return "\n".join([*lines, *_notes(result)])


def provision_text(result: Result) -> str:
    provision = result["provision"]
    style = {"ifrs9": "IFRS 9", "cecl": "CECL"}[provision["style"]]
    lines = [
        f"Provision in the {style} style on {result['book']['report_date']}",
        f"{'Group':<12}{'Loans':>10}{'Balance':>18}{'Provision':>16}",
    ]
    for group in provision["groups"]:
        lines.append(
            f"{GROUPS[group['id']]:<12}{group['loans']:>10,}{group['balance']:>18,.0f}"
            f"{group['provision']:>16,.0f}"
        )
    lines.append(f"{'Total':<40}{provision['total']:>16,.0f}")
    for scenario, asked in zip(
        provision["by_scenario"], result["settings"]["scenarios"], strict=True
    ):
        lines.append(
            f"  {asked['label']} alone: {scenario['provision']:,.0f} "
            f"(weight {percent(asked['weight'])})"
        )
    return "\n".join([*lines, *_notes(result)])


def backtest_text(result: Result) -> str:
    test = result["backtest"]
    if test is None:
        return "\n".join(["The test on your past could not be made.", *_notes(result)])
    names = {"cash": "Cash", "defaults": "Defaults", "net_loss": "Net loss"}
    lines = [
        f"The last {test['hidden_steps']} steps were hidden, forecast and then compared.",
        f"{'Date':<12}{'Measure':<10}{'Forecast':>16}{'Real':>16}{'Simple method':>16}",
    ]
    for row in test["rows"]:
        lines.append(
            f"{row['date']:<12}{names[row['measure']]:<10}{row['forecast']:>16,.0f}"
            f"{row['actual']:>16,.0f}{row['simple_method']:>16,.0f}"
        )
    return "\n".join(lines)


def _notes(result: Result) -> list[str]:
    return (
        ["", *(f"Note: {warning}" for warning in result["warnings"])] if result["warnings"] else []
    )


def change_text(found: dict[str, Any]) -> str:
    """The three largest causes of each change."""
    names = {"cash": "Cash", "net_loss": "Net loss", "provision": "Provision"}
    lines = [
        f"What changed from {found['from']} to {found['to']}, "
        f"for the next {found['steps']} {found['time_step']}s"
    ]
    for change in found["changes"]:
        gain = change["now"] - change["before"]
        lines.append(f"{names[change['measure']]}: {change['now']:,.0f} ({gain:+,.0f})")
        lines += [
            f"  {cause['amount']:>+14,.0f}  {cause['text']}" for cause in change["causes"][:3]
        ]
    return "\n".join(lines)
