"""The command line: what it prints, what it writes and its exit codes."""

import csv
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from rollcast.cli import CANNOT_READ, DONE, MUST_FIX, NOT_ENOUGH, WRONG_COMMAND, main
from rollcast.result import result_problems

SAMPLE = "web/public/samples/sample-car-loans.csv"
Run = Callable[..., tuple[int, str, str]]
HEAD = "loan_id,snapshot_date,balance,days_late,interest_rate,scheduled_payment,months_left\n"


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Run:
    def go(*arguments: str | Path) -> tuple[int, str, str]:
        code = main([str(a) for a in arguments])
        out = capsys.readouterr()
        return code, out.out, out.err

    return go


def _book(path: Path, months: int, broken: bool = False) -> Path:
    lines = [HEAD]
    for month in range(1, months + 1):
        for loan in range(20):
            days = "" if broken else 30 * (loan % 5 == 0)
            owed = 1000 - 50 * month
            lines.append(f"L{loan},2026-{month:02}-28,{owed},{days},0.1,60,{24 - month}\n")
    path.write_text("".join(lines))
    return path


def test_check_says_what_was_found(run: Run) -> None:
    code, out, _ = run("check", SAMPLE)
    assert code == DONE
    assert "18 snapshots (monthly)" in out
    assert "Same loan twice" in out


def test_forecast_gives_the_shared_result_format(run: Run, tmp_path: Path) -> None:
    code, out, _ = run("forecast", _book(tmp_path / "book.csv", 7), "--json")
    assert code == DONE
    assert result_problems(json.loads(out)) == []


@pytest.mark.parametrize(
    ("job", "words"),
    [("forecast", "Total"), ("provision", "Stage 3"), ("backtest", "Simple method")],
)
def test_text_for_people(run: Run, tmp_path: Path, job: str, words: str) -> None:
    code, out, _ = run(job, _book(tmp_path / "book.csv", 7))
    assert code == DONE
    assert words in out


def test_explain_compares_with_the_last_snapshot_or_an_earlier_file(
    run: Run, tmp_path: Path
) -> None:
    old, new = _book(tmp_path / "old.csv", 4), _book(tmp_path / "new.csv", 6)
    code, out, _ = run("explain", new)
    assert code == DONE
    assert "from 2026-05-28 to 2026-06-28" in out
    code, out, _ = run("explain", new, "--before", old, "--json")
    assert code == DONE
    assert json.loads(out)["from"] == "2026-04-28"
    assert run("explain", old, "--before", new)[0] == NOT_ENOUGH


def test_settings_and_mapping_files_are_used(run: Run, tmp_path: Path) -> None:
    settings, mapping = tmp_path / "settings.json", tmp_path / "mapping.json"
    book = _book(tmp_path / "book.csv", 4)
    settings.write_text('{"steps": 3, "provision": {"style": "cecl"}}')
    assert run("check", book, "--save-mapping", mapping)[0] == DONE
    code, out, _ = run("forecast", book, "--settings", settings, "--mapping", mapping, "--json")
    result: dict[str, Any] = json.loads(out)
    assert code == DONE
    assert len(result["scenarios"][0]["steps"]) == 3
    assert result["provision"]["style"] == "cecl"


def test_the_report_has_no_scripts_and_is_safe(run: Run, tmp_path: Path) -> None:
    book = tmp_path / "book.csv"
    text = _book(book, 4).read_text().replace("L5,", "<b>=1+1</b>,").replace("L10,", "=1+1,")
    book.write_text(text)
    page, late = tmp_path / "report.html", tmp_path / "late.csv"
    assert run("report", book, "--out", page, "--late-loans", late)[0] == DONE
    html = page.read_text()
    assert "<script" not in html
    assert "<b>" not in html
    assert "&lt;b&gt;" in html
    names = [row[0] for row in csv.reader(late.read_text().splitlines())]
    assert "'=1+1" in names


@pytest.mark.parametrize("content", ["", "not a table"])
def test_a_file_that_cannot_be_read(run: Run, tmp_path: Path, content: str) -> None:
    path = tmp_path / "book.csv"
    path.write_text(content)
    code, _, error = run("forecast", path)
    assert code in (CANNOT_READ, MUST_FIX)
    assert error.strip()


def test_exit_codes(run: Run, tmp_path: Path) -> None:
    assert run("check", tmp_path / "missing.csv")[0] == CANNOT_READ
    bad = tmp_path / "bad.json"
    bad.write_text('{"steps": 0}')
    assert run("forecast", SAMPLE, "--settings", bad)[0] == WRONG_COMMAND
    bad.write_text("{")
    assert run("forecast", SAMPLE, "--settings", bad)[0] == WRONG_COMMAND
    no_date = tmp_path / "no_date.csv"
    no_date.write_text(HEAD.replace("snapshot_date,", "") + "A,100,0,0.1,10,12\n")
    assert run("forecast", no_date)[0] == MUST_FIX
    assert run("forecast", no_date, "--date", "2026-01-31")[0] == DONE
    code, _, error = run("backtest", _book(tmp_path / "short.csv", 4))
    assert code == NOT_ENOUGH
    assert "six snapshots" in error
    with pytest.raises(SystemExit) as stopped:
        run("unknown")
    assert stopped.value.code == WRONG_COMMAND


def test_a_weekly_file_keeps_its_step_when_settings_change(run: Run, tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"steps": 5}')
    sample = "web/public/samples/sample-personal-loans.csv"
    code, out, _ = run("forecast", sample, "--settings", settings, "--json")
    assert code == DONE
    assert json.loads(out)["book"]["time_step"] == "week"
