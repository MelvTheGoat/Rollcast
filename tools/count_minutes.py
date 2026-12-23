"""Count the machine minutes of the newest good run of each workflow, for the results page.

The repo is public, so these minutes are free. The count shows what a rebuild would need.

Run: uv run python -m tools.count_minutes   (needs the GitHub command line tool, gh)
"""

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = "repos/MelvTheGoat/Rollcast/actions"
WORKFLOWS = ("load-cars", "learn", "monthly", "checks")
FILE = Path("docs/measured/minutes.json")


def ask(path: str) -> dict[str, Any]:
    command = ["gh", "api", f"{REPO}/{path}"]
    found = subprocess.run(command, check=True, capture_output=True)  # noqa: S603
    result: dict[str, Any] = json.loads(found.stdout)
    return result


def minutes(jobs: list[dict[str, Any]]) -> float:
    """The time of all jobs added up. Jobs that ran side by side all count."""
    total = 0.0
    for job in jobs:
        if job["conclusion"] == "success":
            start, end = (dt.datetime.fromisoformat(job[k]) for k in ("started_at", "completed_at"))
            total += (end - start).total_seconds() / 60
    return total


def main() -> int:
    found = []
    for name in WORKFLOWS:
        runs = ask(f"workflows/{name}.yml/runs?status=success&per_page=1")["workflow_runs"]
        if not runs:
            continue
        # No workflow has more than 100 jobs.
        jobs = ask(f"runs/{runs[0]['id']}/jobs?per_page=100")["jobs"]
        found.append(
            {
                "workflow": runs[0]["name"],
                "day": runs[0]["created_at"][:10],
                "jobs": len(jobs),
                "minutes": round(minutes(jobs)),
            }
        )
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    print(FILE.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
