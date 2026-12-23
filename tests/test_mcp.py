"""The tools for AI assistants: only the allowed folder, and no single loans unless asked for."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from rollcast.mcp import VERSIONS, Tools, reply_to, serve

HEAD = "loan_id,snapshot_date,balance,days_late,interest_rate,scheduled_payment,months_left\n"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    allowed = tmp_path / "loans"
    (allowed / "old").mkdir(parents=True)
    end = "0.1,60,20\n"
    for path, months in ((allowed / "book.csv", 7), (allowed / "old/book.csv", 5)):
        rows = [
            f"SECRET-{loan},2026-{month:02}-28,{1000 - 50 * month},{30 * (loan % 5 == 0)},{end}"
            for month in range(1, months + 1)
            for loan in range(20)
        ]
        path.write_text(HEAD + "".join(rows))
    (tmp_path / "outside.csv").write_text(HEAD)
    (allowed / "link.csv").symlink_to(tmp_path / "outside.csv")
    (allowed / "notes.md").write_text("private")
    (allowed / ".hidden.csv").write_text(HEAD)
    return allowed


def _call(tools: Tools, name: str, **values: Any) -> tuple[bool, Any]:
    message = {"id": 1, "method": "tools/call", "params": {"name": name, "arguments": values}}
    answer = reply_to(message, tools)
    assert answer is not None
    found = answer["result"]
    if found.get("isError"):
        return False, found["content"][0]["text"]
    assert json.loads(found["content"][0]["text"]) == found["structuredContent"]
    return True, found["structuredContent"]


def test_a_whole_talk(folder: Path) -> None:
    asked = [
        {
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {"protocolVersion": VERSIONS[1]},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "other"},
    ]
    lines = [*(json.dumps(one) for one in asked), "not json", ""]
    out = io.StringIO()
    serve(Tools(folder, False), io.StringIO("\n".join(lines)), out)
    first, tools, ping, unknown, broken = (json.loads(line) for line in out.getvalue().splitlines())
    assert first["result"]["protocolVersion"] == VERSIONS[1]
    names = [tool["name"] for tool in tools["result"]["tools"]]
    assert names == ["list_files", "check_file", "forecast", "explain_change"]
    assert ping["result"] == {}
    assert unknown["error"]["code"] == -32601
    assert broken["error"]["code"] == -32700


def test_only_loan_files_in_the_folder_are_listed(folder: Path) -> None:
    _, found = _call(Tools(folder, False), "list_files")
    assert [one["file"] for one in found["files"]] == ["book.csv", "old/book.csv"]


@pytest.mark.parametrize(
    "name", ["../outside.csv", "link.csv", "/etc/passwd", "notes.md", "old", "missing.csv", "a\0b"]
)
def test_nothing_else_can_be_read(folder: Path, name: str) -> None:
    fine, text = _call(Tools(folder, True), "check_file", file=name)
    assert not fine
    assert "loan file" in text.lower()


def test_forecast_and_explain(folder: Path) -> None:
    tools = Tools(folder, False)
    assert _call(tools, "check_file", file="book.csv")[1]["loans"] == 20
    fine, result = _call(tools, "forecast", file="book.csv", settings={"steps": 3})
    assert fine
    assert len(result["scenarios"][0]["steps"]) == 3
    fine, change = _call(tools, "explain_change", file="book.csv", earlier_file="old/book.csv")
    assert fine
    assert change["from"] == "2026-05-28"
    assert _call(tools, "explain_change", file="book.csv")[1]["from"] == "2026-06-28"


def test_single_loans_are_shown_only_if_the_user_said_so(folder: Path) -> None:
    closed, opened = Tools(folder, False), Tools(folder, True)
    for name in ("check_file", "forecast", "explain_change"):
        assert "SECRET" not in json.dumps(_call(closed, name, file="book.csv")[1])
    message = {"id": 1, "method": "tools/call", "params": {"name": "late_loans", "arguments": {}}}
    refused = reply_to(message, closed)
    assert refused is not None
    assert "error" in refused
    _, found = _call(opened, "late_loans", file="book.csv", count=2)
    assert len(found["late_loans"]) == 2
    assert found["late_loans"][0]["loan_id"].startswith("SECRET")


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"file": 3},
        {"file": "book.csv", "more": 1},
        {"file": "book.csv", "settings": {"steps": 0}},
    ],
)
def test_wrong_input_gives_a_message(folder: Path, values: dict[str, Any]) -> None:
    fine, text = _call(Tools(folder, False), "forecast", **values)
    assert not fine
    assert text
