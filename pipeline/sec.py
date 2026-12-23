"""Ask the SEC for filing dates and for the lender's own monthly report.

The SEC wants a contact email in every request and at most 10 requests a second. The email comes
from the secret SEC_CONTACT_EMAIL. Without it, nothing is asked.
"""

import datetime as dt
import os
from dataclasses import dataclass

from pipeline.web import Web

LIMIT = 8.0  # requests a second for all jobs together, below the 10 that the SEC allows


@dataclass(frozen=True)
class Form:
    cik: int
    accession: str
    kind: str
    filed: dt.date
    period: str

    @property
    def folder(self) -> str:
        return f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{self.accession}"


def sec_web(jobs: int = 1) -> Web | None:
    """The SEC with our share of its limit, or None if there is no contact email."""
    email = os.environ.get("SEC_CONTACT_EMAIL", "").strip()
    return Web(f"Rollcast {email}", LIMIT / jobs) if email else None


def list_forms(web: Web, cik: int, kinds: tuple[str, ...] = ("ABS-EE", "10-D")) -> list[Form]:
    """All forms of a pool, with the day each one was filed."""
    base = "https://data.sec.gov/submissions"
    main = web.json(f"{base}/CIK{cik:010d}.json")["filings"]
    tables = [main["recent"]]
    tables += [web.json(f"{base}/{older['name']}") for older in main.get("files", [])]
    forms = []
    for table in tables:
        for number, kind, filed, period in zip(
            table["accessionNumber"],
            table["form"],
            table["filingDate"],
            table["reportDate"],
            strict=True,
        ):
            if kind.removesuffix("/A") in kinds:
                day = dt.date.fromisoformat(filed)
                forms.append(Form(cik, number.replace("-", ""), kind, day, period))
    return forms


def report_text(web: Web, form: Form) -> str | None:
    """The lender's monthly report, Exhibit 99 of form 10-D, as HTML."""
    names = [item["name"] for item in web.json(f"{form.folder}/index.json")["directory"]["item"]]
    pages = [name for name in names if name.lower().endswith((".htm", ".html", ".txt"))]
    reports = [name for name in pages if "99" in name.split(".")[0].replace(form.accession, "")]
    if not reports:
        return None
    return web.read(f"{form.folder}/{sorted(reports)[0]}").decode("utf-8", "replace")
