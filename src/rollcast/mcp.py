"""Tools for AI assistants, over the Model Context Protocol (MCP).

The assistant starts this program and talks to it through its input and output, one JSON message on
each line. It reads only the folder that the user names. What it answers goes to the assistant, so
it gives sums only. Single loans are shown only if the user starts it with --show-loans.
"""

import datetime as dt
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from rollcast import __version__
from rollcast.change import explain_change, explain_last_step
from rollcast.forecast import ForecastError
from rollcast.mapping import MappingError
from rollcast.reader import ReadError
from rollcast.settings import SettingsError
from rollcast.work import Opened, forecast, open_file

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
KINDS = (".csv", ".xlsx", ".xls", ".parquet", ".txt", ".tsv")
MOST_FILES = 200
MOST_LOANS = 50
BAD_JSON, BAD_REQUEST, NO_METHOD, BAD_INPUT = -32700, -32600, -32601, -32602
INSTRUCTIONS = (
    "Rollcast reads loan files and forecasts cash, defaults, losses and the provision. Start with "
    "list_files and check_file. Tell the user about the warnings in a result. The numbers are "
    "forecasts, not financial or accounting advice."
)
Values = dict[str, Any]


class ToolError(Exception):
    """A tool could not do its work. The message is for the assistant and the user."""


def _file(text: str) -> Values:
    return {"type": "string", "description": text}


FILE = _file("Name of the loan file, as list_files gives it")
SETTINGS = {
    "type": "object",
    "description": 'Only the settings to change, such as {"steps": 24} or '
    '{"provision": {"style": "cecl"}}',
}
DATE = _file("Report date such as 2026-01-31, only if the file has no date column")


class Tools:
    """What the assistant can ask for."""

    def __init__(self, folder: Path, show_loans: bool) -> None:
        self.folder = folder.resolve(strict=True)
        if not self.folder.is_dir():
            raise NotADirectoryError(f"{folder} is not a folder")
        self.jobs: dict[str, tuple[str, Values, list[str], Callable[..., Values]]] = {
            "list_files": (
                "List the loan files in the folder that the user allowed",
                {},
                [],
                self.list_files,
            ),
            "check_file": (
                "Check a loan file: what was found, how the columns were matched and what is wrong",
                {"file": FILE, "date": DATE},
                ["file"],
                self.check_file,
            ),
            "forecast": (
                "Forecast cash, defaults and net losses for each month or week, in a base, an "
                "adverse and a severe economy, with the provision and a test on the past",
                {"file": FILE, "settings": SETTINGS, "date": DATE},
                ["file"],
                self.forecast,
            ),
            "explain_change": (
                "Say why the forecast changed, with the causes and their size in money. Compares "
                "the newest snapshot with the one before it, or with an earlier file",
                {"file": FILE, "earlier_file": _file("An older loan file"), "settings": SETTINGS},
                ["file"],
                self.explain_change,
            ),
        }
        if show_loans:
            self.jobs["late_loans"] = (
                "List the late loans with the most money at risk, with loan IDs and reasons",
                {"file": FILE, "count": {"type": "integer", "minimum": 1, "maximum": MOST_LOANS}},
                ["file"],
                self.late_loans,
            )

    def listed(self) -> list[Values]:
        return [
            {
                "name": name,
                "description": text,
                "inputSchema": {
                    "type": "object",
                    "properties": inputs,
                    "required": needed,
                    "additionalProperties": False,
                },
                "annotations": {"readOnlyHint": True, "openWorldHint": False},
            }
            for name, (text, inputs, needed, _) in self.jobs.items()
        ]

    def call(self, name: str, values: Values) -> Values:
        _, inputs, needed, job = self.jobs[name]
        if unknown := sorted(set(values) - set(inputs)):
            raise ToolError(f"This tool has no input called {', '.join(unknown)}.")
        if missing := [one for one in needed if one not in values]:
            raise ToolError(f"This tool needs: {', '.join(missing)}.")
        kinds = {"string": str, "object": dict, "integer": int}
        for key, value in values.items():
            if not isinstance(value, kinds[inputs[key]["type"]]) or isinstance(value, bool):
                raise ToolError(f"{key} must be of the type {inputs[key]['type']}.")
        try:
            return job(**values)
        except (ReadError, MappingError, SettingsError, ForecastError) as error:
            raise ToolError(str(error)) from error

    def _path(self, name: str) -> Path:
        """The file with this name, only if it really lies in the folder."""
        try:
            path = (self.folder / name).resolve(strict=True)
        except (OSError, ValueError):
            path = None
        # A link that leads out of the folder ends here too, because the path was resolved.
        if path is None or not path.is_relative_to(self.folder) or not path.is_file():
            raise ToolError(f"There is no loan file called {name} in the folder.")
        if path.suffix.lower() not in KINDS:
            raise ToolError("Loan files are CSV, Excel or Parquet.")
        return path

    def _open(self, name: str, settings: Values | None = None, date: str | None = None) -> Opened:
        path = self._path(name)
        try:
            day = dt.date.fromisoformat(date) if date else None
        except ValueError as error:
            raise ToolError(f"{date} is not a date like 2026-01-31.") from error
        return open_file(path, path.name, None, settings, day)

    def _ready(self, name: str, settings: Values | None = None, date: str | None = None) -> Opened:
        opened = self._open(name, settings, date)
        if not opened.can_forecast:
            wrong = [p["title"] for p in opened.summary()["problems"] if p["level"] == "stop"]
            raise ToolError(f"{name} has a problem that must be fixed first: {'. '.join(wrong)}.")
        return opened

    def list_files(self) -> Values:
        found = []
        for path in sorted(self.folder.rglob("*")):
            name = path.relative_to(self.folder)
            hidden = any(part.startswith(".") for part in name.parts)
            if hidden or path.suffix.lower() not in KINDS or not path.is_file():
                continue
            if path.resolve().is_relative_to(self.folder):
                found.append({"file": name.as_posix(), "bytes": path.stat().st_size})
        return {"files": found[:MOST_FILES], "more": max(0, len(found) - MOST_FILES)}

    def check_file(self, file: str, date: str | None = None) -> Values:
        return self._open(file, None, date).summary()

    def forecast(
        self, file: str, settings: Values | None = None, date: str | None = None
    ) -> Values:
        result = forecast(self._ready(file, settings, date))
        kept = ("book", "warnings", "scenarios", "provision", "backtest")
        return {name: result[name] for name in kept}

    def explain_change(
        self, file: str, earlier_file: str | None = None, settings: Values | None = None
    ) -> Values:
        now = self._ready(file, settings)
        if earlier_file is None:
            return explain_last_step(now.checked)
        return explain_change(now.checked, self._ready(earlier_file, settings).checked)

    def late_loans(self, file: str, count: int = 10) -> Values:
        late = forecast(self._ready(file))["late_loans"]
        return {"late_loans": late[: max(1, min(count, MOST_LOANS))], "all": len(late)}


def reply_to(message: Any, tools: Tools) -> Values | None:
    """The answer to one message. A message without an ID wants no answer."""
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return _error(None, BAD_REQUEST, "This is not a request.")
    if "id" not in message:
        return None
    number, method = message["id"], message["method"]
    inputs = message.get("params") or {}
    if not isinstance(inputs, dict):
        return _error(number, BAD_INPUT, "params must be an object")
    if method == "initialize":
        asked = inputs.get("protocolVersion")
        found: Values = {
            "protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "rollcast", "version": __version__},
            "instructions": INSTRUCTIONS,
        }
    elif method == "ping":
        found = {}
    elif method == "tools/list":
        found = {"tools": tools.listed()}
    elif method == "tools/call":
        name, values = inputs.get("name"), inputs.get("arguments") or {}
        if name not in tools.jobs or not isinstance(values, dict):
            return _error(number, BAD_INPUT, f"There is no tool called {name}.")
        found = _call(tools, name, values)
    else:
        return _error(number, NO_METHOD, f"{method} is not known here")
    return {"jsonrpc": "2.0", "id": number, "result": found}


def _call(tools: Tools, name: str, values: Values) -> Values:
    try:
        found = tools.call(name, values)
    except ToolError as error:
        return {"content": [{"type": "text", "text": str(error)}], "isError": True}
    except Exception as error:
        # The kind of error only. A message could hold values from the file.
        text = f"Rollcast could not do this ({type(error).__name__})."
        return {"content": [{"type": "text", "text": text}], "isError": True}
    text = json.dumps(found, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "structuredContent": found}


def _error(number: Any, code: int, text: str) -> Values:
    return {"jsonrpc": "2.0", "id": number, "error": {"code": code, "message": text}}


def serve(tools: Tools, source: IO[str] | None = None, target: IO[str] | None = None) -> None:
    """Answer messages until the input ends."""
    source, target = source or sys.stdin, target or sys.stdout
    for line in source:
        if not line.strip():
            continue
        try:
            answer = reply_to(json.loads(line), tools)
        except json.JSONDecodeError:
            answer = _error(None, BAD_JSON, "This line is not JSON.")
        if answer is not None:
            target.write(json.dumps(answer, ensure_ascii=False) + "\n")
            target.flush()
