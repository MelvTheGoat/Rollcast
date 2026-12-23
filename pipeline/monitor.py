"""Look for problems in the data, the forecasts, the jobs and the links.

It writes track-record/status.json for the status page. With --issue it also opens an issue on
GitHub when something is wrong, and closes it when all is well again.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.pool_history import month_number
from pipeline.promote import read_state

RECORD = Path("track-record")
REPO = "MelvTheGoat/Rollcast"
TITLE = "The monthly check found a problem"
FILED_BY_DAY = 25  # by this day the files for the month before should be public
LATE_LIMIT = 10  # percent of the running pools
DRIFT_LIMIT = 1.5  # a move that is this much more or less common than a year ago
ERROR_LIMIT = 1.5  # the error of saved forecasts against the error in the test
INSIDE_LIMIT = 60  # percent of the results inside the range
ENOUGH = 50  # forecasts with a result before they are judged
MOST_DAYS = {"load-cars.yml": 40, "load-economy.yml": 40, "learn.yml": 130}
LINK = re.compile(r"""(?<![\w/])https?://[^\s<>"')\]`]+""")


@dataclass(frozen=True)
class Finding:
    """One check. "ok" is True, False, or None if it could not be made yet."""

    name: str
    ok: bool | None
    text: str


def late_filings(pools: list[dict[str, Any]], today: dt.date) -> Finding:
    """Pools that still run but whose newest file is older than it should be."""
    wanted = month_number(today) - (1 if today.day >= FILED_BY_DAY else 2)
    running = [pool for pool in pools if pool["state"] == "live"]
    late = [
        pool
        for pool in running
        if month_number(dt.date.fromisoformat(f"{pool['last_month']}-01")) < wanted
    ]
    share = 100 * len(late) / max(1, len(running))
    text = f"{len(late)} of {len(running)} running pools have no file for the month they should."
    if late:
        lenders = sorted({pool["lender"] for pool in late})
        text += f" Lenders: {', '.join(lenders)}."
    return Finding("Late files", share <= LATE_LIMIT, text)


def data_faults(pools: list[dict[str, Any]], before: list[dict[str, Any]]) -> Finding:
    """Pools that were used before and now fail a check."""
    used = {pool["cik"] for pool in before if pool["state"] != "left out"}
    lost = [pool for pool in pools if pool["state"] == "left out" and pool["cik"] in used]
    if not lost:
        out = sum(pool["state"] == "left out" for pool in pools)
        return Finding("Faults in the data", True, f"No new faults. {out} pools are left out.")
    names = "; ".join(f"{pool['name']}: {', '.join(pool['reasons'])}" for pool in lost)
    return Finding("Faults in the data", False, f"{len(lost)} pools fail a check now. {names}.")


def drift(moves: pl.DataFrame, live: list[int]) -> Finding:
    """Compare how loans moved in the last three months with the same months a year before."""
    names = ["on time", "30 days late", "60 days late", "90 days late", "120 days late"]
    after = [*names, "default", "paid off"]
    mine = moves.filter(pl.col("cik").is_in(live), pl.col("before") < 5)
    if mine.is_empty():
        return Finding("Change in how loans move", None, "There are no running pools.")
    last = mine.select(pl.col("month").max()).item()
    # Every pool files on its own day, so the newest month can be half empty.
    number = pl.col("month").dt.year() * 12 + pl.col("month").dt.month() - 1
    end = month_number(last) - 1

    def shares(newest: int) -> dict[tuple[int, int], float]:
        part = mine.filter(number.is_between(newest - 2, newest))
        counts = part.group_by("before", "status").agg(pl.col("loans").sum())
        share = pl.col("loans") / pl.col("loans").sum().over("before")
        return {(a, b): s for a, b, s in counts.select("before", "status", share).iter_rows()}

    now, then = shares(end), shares(end - 12)
    # Rare moves change a lot by luck.
    changes = {key: now[key] / then[key] for key in now if key in then and then[key] >= 0.01}
    far = {k: v for k, v in changes.items() if not 1 / DRIFT_LIMIT <= v <= DRIFT_LIMIT}
    if not changes:
        return Finding("Change in how loans move", None, "There is less than a year of data.")
    if not far:
        text = "No common move between groups is much more or less common than a year ago."
        return Finding("Change in how loans move", True, text)
    said = "; ".join(
        f"{names[a]} to {after[b]}: {100 * now[a, b]:.1f}% of loans, {100 * then[a, b]:.1f}% then"
        for a, b in sorted(far)
    )
    return Finding("Change in how loans move", False, f"Compared with a year ago: {said}.")


def accuracy(summary: dict[str, Any]) -> list[Finding]:
    """Compare the saved forecasts with what the test on past months promised."""
    test = {(row["target"], row["horizon_in_months"]): row for row in summary["test"]}
    judged = [row for row in summary["saved"] if row["forecasts"] >= ENOUGH]
    if not judged:
        text = "Too few saved forecasts have a result yet."
        return [Finding("Accuracy", None, text), Finding("Ranges", None, text)]
    worse, wide = [], []
    for row in judged:
        promised = test.get((row["target"], row["horizon_in_months"]))
        what = f"{row['target'].replace('_', ' ')} at {row['horizon_in_months']} months"
        if promised and row["error_percent"] > ERROR_LIMIT * promised["error_percent"]:
            told = f"{row['error_percent']}%, {promised['error_percent']}% in the test"
            worse.append(f"{what}: error {told}")
        inside = row["inside_range_percent"]
        if inside is not None and inside < INSIDE_LIMIT:
            wide.append(f"{what}: {inside}% inside")
    good = "The errors of saved forecasts are close to those in the test."
    return [
        Finding("Accuracy", not worse, "; ".join(worse) or good),
        Finding("Ranges", not wide, "; ".join(wide) or "The ranges hold enough results."),
    ]


def jobs(last_success: dict[str, dt.date | None], today: dt.date) -> Finding:
    old = [
        f"{name} (last good run: {day or 'never'})"
        for name, day in last_success.items()
        if day is None or (today - day).days > MOST_DAYS[name]
    ]
    text = f"No good run for too long: {', '.join(old)}." if old else "All jobs ran in time."
    return Finding("Scheduled jobs", not old, text)


def find_links(files: list[Path]) -> set[str]:
    return {link.rstrip(".,;:") for path in files for link in LINK.findall(path.read_text())}


def is_broken(link: str) -> bool:
    """Only a clear "not found" counts. Many sites turn programs away, and that is their right."""
    request = urllib.request.Request(link, headers={"User-Agent": "rollcast link check"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=20):  # noqa: S310
            return False
    except urllib.error.HTTPError as error:
        return error.code in (404, 410)
    except (OSError, ValueError):
        return False


def links(files: list[Path], broken: Callable[[str], bool] = is_broken) -> Finding:
    found = sorted(find_links(files))
    with ThreadPoolExecutor(8) as workers:
        bad = [link for link, wrong in zip(found, workers.map(broken, found), strict=True) if wrong]
    text = f"Not found: {', '.join(bad)}." if bad else f"{len(found)} links were checked."
    return Finding("Links in the docs", not bad, text)


def github(path: str, method: str = "GET", content: dict[str, Any] | None = None) -> Any:
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/{path}",
        method=method,
        data=json.dumps(content).encode() if content else None,
        headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
        return json.loads(answer.read())


def last_success() -> dict[str, dt.date | None]:
    found: dict[str, dt.date | None] = {}
    for name in MOST_DAYS:
        runs = github(f"actions/workflows/{name}/runs?status=success&per_page=1")["workflow_runs"]
        found[name] = dt.date.fromisoformat(runs[0]["updated_at"][:10]) if runs else None
    return found


def tell(findings: list[Finding], call: Callable[..., Any] = github) -> None:
    """Keep one open issue while something is wrong."""
    wrong = [finding for finding in findings if finding.ok is False]
    is_open = [
        issue
        for issue in call("issues?state=open&creator=github-actions%5Bbot%5D&per_page=100")
        if issue["title"] == TITLE
    ]
    body = "\n".join(f"- **{finding.name}**: {finding.text}" for finding in wrong)
    if wrong and is_open:
        call(f"issues/{is_open[0]['number']}", "PATCH", {"body": body})
    elif wrong:
        call("issues", "POST", {"title": TITLE, "body": body})
    for issue in [] if wrong else is_open:
        call(f"issues/{issue['number']}/comments", "POST", {"body": "All checks pass again."})
        call(f"issues/{issue['number']}", "PATCH", {"state": "closed"})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("work/cars"))
    parser.add_argument("--before", type=Path, help="the old index.json, to find new faults")
    parser.add_argument("--issue", action="store_true")
    options = parser.parse_args()
    today = dt.datetime.now(dt.UTC).date()
    pools = json.loads((RECORD / "pools" / "index.json").read_text())["pools"]
    before = json.loads(options.before.read_text())["pools"] if options.before else pools
    moves = pl.read_parquet(options.data / "moves.parquet")
    live = [pool["cik"] for pool in pools if pool["state"] == "live"]
    state = read_state(RECORD / "model.json")
    docs = [Path("README.md"), *Path("docs").rglob("*.md")]
    findings = [
        late_filings(pools, today),
        data_faults(pools, before),
        drift(moves, live),
        *accuracy(json.loads((RECORD / "summary.json").read_text())),
        links(docs),
    ]
    if "GH_TOKEN" in os.environ:
        findings.append(jobs(last_success(), today))
    status = {
        "checked_on": today.isoformat(),
        "model_in_use": state["current"],
        "checks": [vars(finding) for finding in findings],
    }
    (RECORD / "status.json").write_text(json.dumps(status, indent=1) + "\n", encoding="utf-8")
    for finding in findings:
        print(
            {True: "ok", False: "PROBLEM", None: "not yet"}[finding.ok],
            finding.name,
            "|",
            finding.text,
        )
    if options.issue:
        tell(findings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
