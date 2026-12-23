"""Ask websites for files, slowly enough for their rules, and try again when a request fails."""

import json
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TRIES = 6
LONGEST_WAIT = 600.0  # seconds
BUSY = {408, 425, 429, 500, 502, 503, 504}


def seconds_to_wait(headers: dict[str, str]) -> float:
    """How long the site asks us to wait, or 0 if it does not say."""
    low = {name.lower(): value for name, value in headers.items()}
    if low.get("retry-after", "").isdigit():
        return min(float(low["retry-after"]), LONGEST_WAIT)
    reset = re.search(r"\bt=(\d+)", low.get("ratelimit", ""))
    return min(float(reset[1]), LONGEST_WAIT) if reset else 0.0


class Web:
    """One site. All threads together stay below its limit."""

    def __init__(self, agent: str, per_second: float) -> None:
        self.agent = agent
        self.wait = 1 / per_second
        self._lock = threading.Lock()
        self._next = 0.0

    def _turn(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + self.wait
        time.sleep(max(0.0, start - now))

    def _pause(self, seconds: float) -> None:
        with self._lock:
            self._next = max(self._next, time.monotonic() + seconds)

    def open(self, url: str) -> Any:
        if not url.startswith("https://"):
            raise ValueError(f"not a secure address: {url}")
        for attempt in range(TRIES):
            self._turn()
            request = urllib.request.Request(url, headers={"User-Agent": self.agent})  # noqa: S310
            try:
                return urllib.request.urlopen(request, timeout=120)  # noqa: S310
            except urllib.error.HTTPError as error:
                if error.code not in BUSY or attempt == TRIES - 1:
                    raise
                asked = seconds_to_wait(dict(error.headers.items()))
                if asked:
                    # Every thread waits, because the limit is for all of them.
                    self._pause(asked + 1)
                    continue
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == TRIES - 1:
                    raise
            time.sleep(min(60, 3 * 2**attempt))
        raise AssertionError("not reached")

    def read(self, url: str) -> bytes:
        for attempt in range(TRIES):
            try:
                with self.open(url) as answer:
                    data: bytes = answer.read()
                return data
            except (TimeoutError, ConnectionError, OSError) as error:
                if isinstance(error, urllib.error.HTTPError) or attempt == TRIES - 1:
                    raise
                time.sleep(3 * 2**attempt)
        raise AssertionError("not reached")

    def json(self, url: str) -> Any:
        return json.loads(self.read(url))

    def save(self, url: str, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.read(url))
        return path
