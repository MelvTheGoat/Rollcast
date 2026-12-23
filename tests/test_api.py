"""The local web API: answers, clear errors, and who may use it."""

import http.client
import json
import threading
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode

import pytest

from rollcast import api
from rollcast.result import result_problems

HEAD = "loan_id,snapshot_date,balance,days_late,interest_rate,scheduled_payment,months_left\n"


def _book(months: int) -> bytes:
    rows = [
        f"SECRET-{loan},2026-{month:02}-28,{1000 - 50 * month},{30 * (loan % 5 == 0)},0.1,60,20\n"
        for month in range(1, months + 1)
        for loan in range(20)
    ]
    return (HEAD + "".join(rows)).encode()


BOOK = _book(7)


@pytest.fixture(scope="module")
def server() -> Iterator[api.Server]:
    with api.Server("127.0.0.1", 0, None) as running:
        thread = threading.Thread(target=running.serve_forever)
        thread.start()
        yield running
        running.shutdown()
        thread.join()


def _ask(
    server: api.Server,
    path: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    **options: str,
) -> tuple[int, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=30)
    address = f"{path}?{urlencode(options)}" if options else path
    connection.request("GET" if body is None else "POST", address, body, headers or {})
    response = connection.getresponse()
    text = response.read().decode()
    connection.close()
    is_page = "html" in response.headers["Content-Type"]
    return response.status, text if is_page else json.loads(text)


def test_help_and_health(server: api.Server) -> None:
    assert _ask(server, "/health") == (200, {"status": "ok"})
    assert "/forecast" in _ask(server, "/")[1]["paths"]
    assert _ask(server, "/nothing")[0] == 404


def test_every_job_gives_its_part(server: api.Server) -> None:
    assert _ask(server, "/check", BOOK, name="a.csv")[1]["loans"] == 20
    status, result = _ask(server, "/forecast", BOOK, name="a.csv", settings='{"steps": 4}')
    assert status == 200
    assert result_problems(result) == []
    assert len(result["scenarios"][0]["steps"]) == 4
    assert _ask(server, "/provision", BOOK, name="a.csv")[1]["style"] == "ifrs9"
    assert _ask(server, "/backtest", BOOK, name="a.csv")[1]["hidden_steps"] == 3
    status, page = _ask(server, "/report", BOOK, name="a.csv")
    assert status == 200
    assert "<h1>" in page


@pytest.mark.parametrize(
    ("body", "options", "status", "code"),
    [
        (BOOK, {}, 400, "no_name"),
        (BOOK, {"name": "a.csv", "date": "soon"}, 400, "bad_date"),
        (BOOK, {"name": "a.csv", "settings": "{"}, 400, "bad_settings"),
        (BOOK, {"name": "a.csv", "settings": '{"steps": 0}'}, 400, "bad_settings"),
        (BOOK, {"name": "a.csv", "mapping": "{}"}, 400, "bad_mapping"),
        (b"PK\x03\x04broken", {"name": "a.xlsx"}, 422, "cannot_read"),
        (b"a,b\n1,2\n", {"name": "a.csv"}, 422, "must_fix"),
    ],
)
def test_errors_have_a_code(
    server: api.Server, body: bytes, options: dict[str, str], status: int, code: str
) -> None:
    found = _ask(server, "/forecast", body, None, **options)
    assert found[0] == status
    assert found[1]["error"] == code
    assert found[1]["message"]


def test_too_little_history(server: api.Server) -> None:
    assert _ask(server, "/backtest", _book(3), name="a.csv")[1]["error"] == "not_enough"


def test_web_pages_may_not_use_it(server: api.Server) -> None:
    assert _ask(server, "/health", headers={"Origin": "https://example.com"})[0] == 403
    assert _ask(server, "/health", headers={"Host": "example.com"})[0] == 403


def test_a_file_that_is_too_large_is_refused(
    server: api.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "LARGEST", 10)
    assert _ask(server, "/check", BOOK, name="a.csv")[0] == 413


def test_the_log_never_holds_loan_data(
    server: api.Server, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*_: Any) -> None:
        raise ValueError("SECRET-1")

    monkeypatch.setattr(api, "open_file", fail)
    status, answer = _ask(server, "/check", BOOK, name="SECRET.csv")
    assert status == 500
    assert "SECRET" not in json.dumps(answer) + capsys.readouterr().err


def test_other_computers_need_a_password() -> None:
    with pytest.raises(ValueError, match="ROLLCAST_TOKEN"):
        api.Server("0.0.0.0", 0, None)  # noqa: S104
    with api.Server("127.0.0.1", 0, "open sesame") as running:
        thread = threading.Thread(target=running.serve_forever)
        thread.start()
        try:
            assert _ask(running, "/")[0] == 401
            assert _ask(running, "/", headers={"Authorization": "Bearer no"})[0] == 401
            assert _ask(running, "/", headers={"Authorization": "Bearer open sesame"})[0] == 200
            assert _ask(running, "/health")[0] == 200
        finally:
            running.shutdown()
            thread.join()
