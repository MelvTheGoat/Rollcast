"""Write the tables in the docs from the shared files, so they cannot go out of date.

Run it with no words to write the docs. Run it with "--check" to only compare.
"""

import json
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from rollcast import spec
from rollcast.mapping import DEFAULT_OPTIONS
from rollcast.settings import default_settings, status_labels

DOCS = Path(__file__).resolve().parent.parent / "docs"
NEEDS = {
    "needed": "Needed",
    "end": "One of these three is needed",
    "history": "Needed when the file has more than one date",
    "useful": "Useful",
}


def table(head: list[str], rows: list[list[str]]) -> str:
    """A Markdown table."""
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def columns_table() -> str:
    rows = [
        [f"`{c.id}`", c.label, NEEDS[c.need], c.meaning, ", ".join(c.names[:4])]
        for c in spec.columns().values()
    ]
    return table(["Column", "Name", "Need", "Meaning", "Names we know, for example"], rows)


def checks_table() -> str:
    parts = []
    for level, meaning in spec.load("checks")["levels"].items():
        rows = [[c.title, c.meaning, c.action] for c in spec.checks().values() if c.level == level]
        title = {
            "stop": "Problems that stop the work",
            "left_out": "Rows that are left out",
            "changed": "Values that are changed",
            "note": "Notes",
        }[level]
        parts.append(
            f"### {title}\n\n{meaning}\n\n"
            + table(["Problem", "Why it matters", "What we do"], rows)
        )
    return "\n\n".join(parts)


def statuses_table() -> str:
    monthly = status_labels(default_settings("month"))
    weekly = status_labels(default_settings("week"))
    meanings = {s["id"]: s["meaning"] for s in spec.load("statuses")["statuses"]}
    rows = [[f"`{s}`", monthly[s], weekly[s], meanings[s]] for s in spec.statuses()]
    return table(["Status", "Monthly loans", "Weekly loans", "Meaning"], rows)


def options_table() -> str:
    options = spec.load("mapping.schema")["properties"]["options"]["properties"]
    rows = [
        [f"`{name}`", o["description"], _choices(o), f"`{DEFAULT_OPTIONS[name]}`"]
        for name, o in options.items()
    ]
    return table(["Option", "Meaning", "Choices", "If there is no sign"], rows)


def settings_table() -> str:
    schema = spec.load("settings.schema")["properties"]
    monthly, weekly = default_settings("month"), default_settings("week")
    rows = []
    for name, rule in schema.items():
        if name in ("version", "scenarios"):
            continue
        if "properties" in rule:
            for part, inner in rule["properties"].items():
                values = (monthly[name][part], weekly[name][part])
                rows.append(_setting_row(f"{name}.{part}", inner, *values))
        else:
            rows.append(_setting_row(name, rule, monthly[name], weekly[name]))
    return table(["Setting", "Meaning", "Allowed", "Monthly start", "Weekly start"], rows)


def scenarios_table() -> str:
    rules = spec.load("settings.schema")["properties"]["scenarios"]["items"]["properties"]
    scenarios = default_settings()["scenarios"]
    rows = [
        [f"`{name}`", rule["description"], *(str(s[name]) for s in scenarios)]
        for name, rule in rules.items()
    ]
    return table(["Setting", "Meaning", *(s["label"] for s in scenarios)], rows)


def _setting_row(name: str, rule: dict[str, Any], month: object, week: object) -> list[str]:
    def show(value: object) -> str:
        return "empty" if value is None else f"`{json.dumps(value)}`".replace('"', "")

    return [f"`{name}`", rule["description"], _choices(rule), show(month), show(week)]


def _choices(rule: dict[str, Any]) -> str:
    if "enum" in rule:
        return ", ".join(f"`{choice}`" for choice in rule["enum"])
    inner = rule.get("items", rule)
    if "minimum" in inner:
        each = " each" if "items" in rule else ""
        return f"{inner['minimum']} to {inner['maximum']}{each}"
    return "a date" if rule.get("format") == "date" else "any"


def result_table() -> str:
    schema = spec.load("result.schema")
    return table(["Field", "Meaning"], list(_fields(schema, "", schema["$defs"])))


def _fields(rule: dict[str, Any], path: str, shared: dict[str, Any]) -> Iterator[list[str]]:
    for name, part in rule.get("properties", {}).items():
        here = f"{path}.{name}" if path else name
        inner = part
        if "anyOf" in part:
            inner = next(option for option in part["anyOf"] if "properties" in option)
        if "$ref" in part:
            inner = {}
        ending = ""
        if part.get("type") == "array" and "properties" in part.get("items", {}):
            inner, ending = part["items"], "[]"
        if "description" in part:
            note = " Has `value`, `low` and `high`." if "$ref" in part else ""
            yield [f"`{here}{ending}`", part["description"] + note]
        yield from _fields(inner, here + ending, shared)


BLOCKS: dict[str, Callable[[], str]] = {
    "columns": columns_table,
    "checks": checks_table,
    "statuses": statuses_table,
    "options": options_table,
    "settings": settings_table,
    "scenarios": scenarios_table,
    "result": result_table,
}


def fill(text: str) -> str:
    """Put fresh tables between the markers of a page."""

    def block(match: re.Match[str]) -> str:
        name = match.group(1)
        return f"<!-- table: {name} -->\n\n{BLOCKS[name]()}\n\n<!-- end -->"

    return re.sub(r"<!-- table: (\w+) -->.*?<!-- end -->", block, text, flags=re.DOTALL)


def main(check_only: bool = False) -> int:
    """Write or compare every page. Return 1 if a page was out of date and not written."""
    old = []
    for page in sorted(DOCS.rglob("*.md")):
        text = page.read_text(encoding="utf-8")
        fresh = fill(text)
        if fresh != text:
            old.append(page.name)
            if not check_only:
                page.write_text(fresh, encoding="utf-8")
    print(f"Out of date: {', '.join(old)}" if old else "The tables in the docs are up to date")
    return 1 if old and check_only else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
