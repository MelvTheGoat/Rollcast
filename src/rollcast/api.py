"""A small local web API. It needs no other packages, and it keeps no file that it is sent.

By default it listens only to this computer. To let other computers in, set a password in the
environment variable ROLLCAST_TOKEN.
"""

import datetime as dt
import hmac
import json
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from rollcast import __version__, spec
from rollcast.forecast import ForecastError
from rollcast.mapping import Mapping, MappingError
from rollcast.reader import ReadError
from rollcast.report import make_report
from rollcast.settings import SettingsError
from rollcast.work import forecast, open_file

LARGEST = 500 * 1024 * 1024  # bytes
LOCAL = ("127.0.0.1", "localhost", "::1")
WAIT = 60  # seconds without a byte before a slow sender is cut off
JOBS = {
    "check": "What was found in the loan file",
    "forecast": "The whole result: forecast, provision, late loans and the test on the past",
    "provision": "The money to set aside",
    "backtest": "The last three steps, forecast and compared",
    "report": "A web page to print",
}
HELP = {
    "name": "rollcast",
    "version": __version__,
    "how": "POST the loan file as the body to one of the paths. Example: "
    "curl --data-binary @book.csv 'http://127.0.0.1:8765/forecast?name=book.csv'",
    "paths": {f"/{job}": text for job, text in JOBS.items()},
    "options": {
        "name": "file name, so the type is known. Needed",
        "date": "report date, such as 2026-01-31, if the file has no date column",
        "settings": "JSON with the settings that you change",
        "mapping": "JSON with a saved mapping",
    },
}


class RequestError(Exception):
    """A request that cannot be answered, with a short code for programs."""

    def __init__(self, status: HTTPStatus, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code = status, code


def _json_option(options: dict[str, str], name: str) -> dict[str, Any] | None:
    if name not in options:
        return None
    try:
        value = json.loads(options[name])
    except json.JSONDecodeError as error:
        message = f"{name} is not JSON: {error}"
        raise RequestError(HTTPStatus.BAD_REQUEST, f"bad_{name}", message) from error
    if not isinstance(value, dict):
        raise RequestError(HTTPStatus.BAD_REQUEST, f"bad_{name}", f"{name} must be a JSON object")
    return value


def _mapping(data: dict[str, Any] | None) -> Mapping | None:
    if data is None:
        return None
    if problems := spec.schema_problems("mapping", data):
        raise MappingError("\n".join(problems))
    return Mapping(data["columns"], data["options"])


def answer(job: str, body: bytes, options: dict[str, str]) -> dict[str, Any] | str:
    """Do one job on one loan file. Only a report is text, all others give JSON."""
    if not options.get("name"):
        raise RequestError(HTTPStatus.BAD_REQUEST, "no_name", "Add ?name=book.csv to the address.")
    try:
        date = dt.date.fromisoformat(options["date"]) if options.get("date") else None
    except ValueError as error:
        raise RequestError(HTTPStatus.BAD_REQUEST, "bad_date", str(error)) from error
    settings = _json_option(options, "settings")
    try:
        mapping = _mapping(_json_option(options, "mapping"))
        opened = open_file(body, options["name"], mapping, settings, date)
    except (SettingsError, MappingError) as error:
        code = "bad_settings" if isinstance(error, SettingsError) else "bad_mapping"
        raise RequestError(HTTPStatus.BAD_REQUEST, code, str(error)) from error
    except ReadError as error:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "cannot_read", str(error)) from error
    if job == "check":
        return opened.summary()
    if not opened.can_forecast:
        titles = [p["title"] for p in opened.summary()["problems"] if p["level"] == "stop"]
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "must_fix", ". ".join(titles))
    try:
        result = forecast(opened)
    except ForecastError as error:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "not_enough", str(error)) from error
    if job == "report":
        return make_report(result)
    if job == "forecast":
        return result
    if result[job] is None:
        message = "A test on your past needs six months or weeks of history."
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "not_enough", message)
    return dict(result[job])


class _Handler(BaseHTTPRequestHandler):
    server: "Server"
    server_version = f"rollcast/{__version__}"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = WAIT

    def do_GET(self) -> None:
        def reply() -> dict[str, Any]:
            path = urlsplit(self.path).path
            if path == "/health":
                return {"status": "ok"}
            if path == "/":
                return HELP
            raise RequestError(HTTPStatus.NOT_FOUND, "no_such_path", "See / for the paths.")

        self._handle(reply)

    def do_POST(self) -> None:
        def reply() -> dict[str, Any] | str:
            address = urlsplit(self.path)
            job = address.path.strip("/")
            if job not in JOBS:
                raise RequestError(HTTPStatus.NOT_FOUND, "no_such_path", "See / for the paths.")
            options = {name: values[-1] for name, values in parse_qs(address.query).items()}
            return answer(job, self._body(), options)

        self._handle(reply)

    def _handle(self, reply: Any) -> None:
        try:
            self._check_sender()
            content = reply()
        except RequestError as error:
            # The rest of the body was not read, so the connection cannot be used again.
            self.close_connection = True
            self._send(error.status, {"error": error.code, "message": str(error)})
        except Exception as error:
            self.close_connection = True
            # The kind of error only. A message could hold values from the file.
            self.log_error("failed with %s", type(error).__name__)
            text = "Something went wrong in Rollcast. The log shows the kind of error."
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "failed", "message": text})
        else:
            self._send(HTTPStatus.OK, content)

    def _check_sender(self) -> None:
        """Stop web pages in a browser from using this API behind the user's back."""
        host = re.sub(r":\d+$", "", self.headers.get("Host", "")).strip("[]").lower()
        if self.headers.get("Origin") or (self.server.is_local and host not in LOCAL):
            raise RequestError(HTTPStatus.FORBIDDEN, "not_allowed", "Web pages may not use this.")
        if self.server.token and urlsplit(self.path).path != "/health":
            given = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(given.encode(), self.server.token.encode()):
                raise RequestError(HTTPStatus.UNAUTHORIZED, "no_token", "Send the right password.")

    def _body(self) -> bytes:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            raise RequestError(HTTPStatus.LENGTH_REQUIRED, "no_length", "Send the file length.")
        if int(length) > LARGEST:
            raise RequestError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", "The file is over 500 MB."
            )
        return self.rfile.read(int(length))

    def _send(self, status: HTTPStatus, content: dict[str, Any] | str) -> None:
        is_page = isinstance(content, str)
        data = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        body = data.encode()
        self.send_response(status)
        self.send_header(
            "Content-Type", f"{'text/html' if is_page else 'application/json'}; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        # Without the query, which can hold column names of the user.
        self.log_message('"%s %s" %s', self.command, urlsplit(self.path).path, code)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, host: str, port: int, token: str | None) -> None:
        self.is_local = host in LOCAL
        if not self.is_local and not token:
            raise ValueError(
                "Other computers could reach this address. Set a password in the environment "
                "variable ROLLCAST_TOKEN first."
            )
        self.token = token
        super().__init__((host, port), _Handler)
