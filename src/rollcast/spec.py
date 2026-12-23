"""Read the shared files that describe the loan file, the settings and the result.

The website reads the same files, so both engines follow the same rules.
"""

import json
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator


@dataclass(frozen=True)
class Column:
    """One column that Rollcast understands."""

    id: str
    label: str
    kind: str
    need: str
    meaning: str
    names: tuple[str, ...]
    not_words: tuple[str, ...]


@dataclass(frozen=True)
class Check:
    """One check on the loan file."""

    id: str
    level: str
    title: str
    action: str
    meaning: str


@cache
def load(name: str) -> dict[str, Any]:
    """Read one shared file by its short name, such as "columns"."""
    text = files("rollcast").joinpath("spec", f"{name}.json").read_text(encoding="utf-8")
    data: dict[str, Any] = json.loads(text)
    return data


@cache
def columns() -> dict[str, Column]:
    """All columns, by ID, in the order they are shown."""
    return {
        c["id"]: Column(**{**c, "names": tuple(c["names"]), "not_words": tuple(c["not_words"])})
        for c in load("columns")["columns"]
    }


@cache
def checks() -> dict[str, Check]:
    """All checks, by ID, with the most serious first."""
    return {c["id"]: Check(**c) for c in load("checks")["checks"]}


@cache
def statuses() -> tuple[str, ...]:
    """The loan statuses, in the order used by every table of moves."""
    return tuple(s["id"] for s in load("statuses")["statuses"])


def schema_problems(name: str, value: object) -> list[str]:
    """Compare a value with a shared schema. Return one plain line for each problem."""
    validator = Draft202012Validator(load(f"{name}.schema"))
    found = sorted(validator.iter_errors(value), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'.'.join(map(str, e.absolute_path)) or name}: {e.message}" for e in found]
