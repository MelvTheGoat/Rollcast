"""The command `rollcast`. The exit code says how it went, so other programs can use it."""

import argparse
import contextlib
import csv
import datetime as dt
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from rollcast import __version__, api, mcp
from rollcast.built_in import OwnModelError, read_own
from rollcast.change import explain_change, explain_last_step
from rollcast.forecast import ForecastError
from rollcast.mapping import MappingError, load_mapping
from rollcast.pack import write_model
from rollcast.reader import ReadError
from rollcast.report import make_report
from rollcast.result import Result
from rollcast.settings import SettingsError
from rollcast.work import (
    Opened,
    backtest_text,
    change_text,
    check_text,
    forecast,
    forecast_text,
    open_file,
    provision_text,
)

DONE = 0
WRONG_COMMAND = 2  # argparse uses this one too
CANNOT_READ = 3
MUST_FIX = 4
NOT_ENOUGH = 5
CODES = """exit codes:
  0  done
  2  the command, the settings or the mapping is wrong
  3  the loan file cannot be read
  4  the loan file has a problem that must be fixed first
  5  there is not enough history for what you asked"""


class _CommandError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _day(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text} is not a date like 2026-01-31") from None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rollcast",
        description="Forecast loan defaults, losses and collections cash from a loan file.",
        epilog=CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"rollcast {__version__}")
    jobs = parser.add_subparsers(dest="job", required=True, metavar="command")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("file", type=Path, help="loan file: CSV, Excel or Parquet")
    shared.add_argument("--mapping", type=Path, help="saved mapping of the columns")
    shared.add_argument("--settings", type=Path, help="settings file, with only what you change")
    shared.add_argument("--model", type=Path, help="your own model, made with rollcast fit")
    shared.add_argument("--date", type=_day, help="report date, if the file has no date column")
    shared.add_argument("--json", action="store_true", help="print JSON for other programs")
    check = jobs.add_parser("check", parents=[shared], help="check a loan file")
    check.add_argument("--save-mapping", type=Path, help="save the guessed mapping to this file")
    jobs.add_parser("forecast", parents=[shared], help="cash, defaults and losses for each step")
    jobs.add_parser("provision", parents=[shared], help="money to set aside for losses")
    jobs.add_parser("backtest", parents=[shared], help="hide the last three steps and test")
    explain = jobs.add_parser("explain", parents=[shared], help="why the forecast has changed")
    explain.add_argument(
        "--before", type=Path, help="an earlier loan file. Without it, the last snapshot is used"
    )
    train = jobs.add_parser("fit", parents=[shared], help="train a model on your own loans")
    train.add_argument("--out", type=Path, required=True, help="file for the model, if it is kept")
    report = jobs.add_parser("report", parents=[shared], help="write a report to print")
    report.add_argument("--out", type=Path, required=True, help="web page to write")
    report.add_argument("--late-loans", type=Path, help="CSV file for the list of late loans")
    serve = jobs.add_parser("serve", help="run the local web API")
    serve.add_argument("--host", default="127.0.0.1", help="address, only this computer by default")
    serve.add_argument("--port", type=int, default=8765)
    mcp = jobs.add_parser("mcp", help="give an AI assistant tools, through any MCP client")
    mcp.add_argument("--folder", type=Path, required=True, help="the only folder it may read")
    mcp.add_argument(
        "--show-loans", action="store_true", help="also let it see single loans and their IDs"
    )
    return parser


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=1, ensure_ascii=False))


def _open(options: argparse.Namespace) -> Opened:
    for path in (options.file, options.mapping, options.settings, options.model):
        if path is not None and not path.is_file():
            code = CANNOT_READ if path == options.file else WRONG_COMMAND
            raise _CommandError(code, f"There is no file {path}.")
    try:
        mapping = load_mapping(options.mapping) if options.mapping else None
        changes = json.loads(options.settings.read_text("utf-8")) if options.settings else None
        if changes is not None and not isinstance(changes, dict):
            raise SettingsError(f"{options.settings.name} must hold one group of settings")
        opened = open_file(options.file, options.file.name, mapping, changes, options.date)
        return opened.with_model(read_own(options.model)) if options.model else opened
    except json.JSONDecodeError as error:
        message = f"{options.settings.name} is not a JSON file: {error}"
        raise _CommandError(WRONG_COMMAND, message) from error
    except (MappingError, SettingsError, OwnModelError) as error:
        raise _CommandError(WRONG_COMMAND, str(error)) from error
    except ReadError as error:
        raise _CommandError(CANNOT_READ, str(error)) from error


def _save_late_loans(result: Result, path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["loan_id", "days_late", "balance", "at_risk", "reasons"])
        for loan in result["late_loans"]:
            name = loan["loan_id"]
            # A spreadsheet must not run a loan ID as a formula.
            safe = f"'{name}" if name[:1] in "=+-@\t\r" else name
            writer.writerow(
                [
                    safe,
                    loan["days_late"],
                    loan["balance"],
                    loan["at_risk"],
                    " ".join(loan["reasons"]),
                ]
            )


def _explain(options: argparse.Namespace, opened: Opened) -> int:
    try:
        if options.before:
            earlier = _open(
                argparse.Namespace(**{**vars(options), "file": options.before, "date": None})
            )
            found = explain_change(opened.checked, earlier.checked)
        else:
            found = explain_last_step(opened.checked)
    except ForecastError as error:
        raise _CommandError(NOT_ENOUGH, str(error)) from error
    if options.json:
        _print_json(found)
    else:
        print(change_text(found))
    return DONE


def _fit(options: argparse.Namespace, opened: Opened) -> int:
    try:
        # Only this command needs the library that trains models.
        from rollcast.fit import fit_own, fit_text
    except ImportError as error:
        message = (
            "Training needs one more library. In the Rollcast folder, run: uv sync --extra fit"
        )
        raise _CommandError(WRONG_COMMAND, message) from error
    if options.model:
        raise _CommandError(WRONG_COMMAND, "Training starts from a built-in model, not --model.")
    try:
        found = fit_own(opened.checked)
    except ForecastError as error:
        raise _CommandError(NOT_ENOUGH, str(error)) from error
    if found.model is not None:
        write_model(options.out, found.model)
    if options.json:
        _print_json(found.test)
    else:
        print(fit_text(found, options.out))
    return DONE


def _run(options: argparse.Namespace) -> int:
    opened = _open(options)
    if options.job == "check":
        if options.save_mapping:
            opened.mapping.save(options.save_mapping)
        if options.json:
            _print_json(opened.summary())
        else:
            print(check_text(opened))
        return DONE if opened.can_forecast else MUST_FIX
    if not opened.can_forecast:
        raise _CommandError(MUST_FIX, check_text(opened))
    if options.job == "explain":
        return _explain(options, opened)
    if options.job == "fit":
        return _fit(options, opened)
    try:
        result = forecast(opened)
    except ForecastError as error:
        raise _CommandError(NOT_ENOUGH, str(error)) from error
    if options.job == "backtest" and result["backtest"] is None:
        raise _CommandError(NOT_ENOUGH, backtest_text(result))
    if options.job == "report":
        options.out.write_text(make_report(result), encoding="utf-8")
        if options.late_loans:
            _save_late_loans(result, options.late_loans)
        if options.json:
            _print_json(result)
        else:
            print(f"Wrote {options.out}")
        return DONE
    part = {"forecast": None, "provision": "provision", "backtest": "backtest"}[options.job]
    show = {"forecast": forecast_text, "provision": provision_text, "backtest": backtest_text}
    if options.json:
        _print_json(result if part is None else result[part])
    else:
        print(show[options.job](result))
    return DONE


def _serve(options: argparse.Namespace) -> int:
    try:
        server = api.Server(options.host, options.port, os.environ.get("ROLLCAST_TOKEN"))
    except (ValueError, OSError) as error:
        raise _CommandError(WRONG_COMMAND, str(error)) from error
    with server:
        print(f"Listening on http://{options.host}:{server.server_port}", file=sys.stderr)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    return DONE


def _mcp(options: argparse.Namespace) -> int:
    try:
        tools = mcp.Tools(options.folder, options.show_loans)
    except OSError as error:
        raise _CommandError(WRONG_COMMAND, f"The folder cannot be used: {error}") from error
    mcp.serve(tools)
    return DONE


def main(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    try:
        if options.job == "serve":
            return _serve(options)
        if options.job == "mcp":
            return _mcp(options)
        return _run(options)
    except _CommandError as error:
        print(error, file=sys.stderr)
        return error.code


if __name__ == "__main__":
    sys.exit(main())
