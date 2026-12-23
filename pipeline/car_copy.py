"""Find car loan pools in the public Parquet copy of the filings on Hugging Face."""

import hashlib
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pipeline.car_file import read_copy, tidy
from pipeline.car_pool import Filing
from pipeline.web import Web

SITE = "https://huggingface.co"
OWNER = "DenyTranDFW"
# Lenders, by the start of the pool name. Leases, mortgages and motorcycles are not here.
LENDERS = {
    "ally_auto": "Ally",
    "americredit_automobile": "AmeriCredit",
    "bmw_vehicle_owner": "BMW",
    "bridgecrest_lending_auto": "Bridgecrest",
    "california_republic_auto": "California Republic",
    "capital_one_prime_auto": "Capital One",
    "carmax_auto_owner": "CarMax",
    "carmax_select": "CarMax Select",
    "carvana_auto": "Carvana",
    "drive_auto": "Drive",
    "exeter_automobile": "Exeter",
    "exeter_select": "Exeter Select",
    "fifth_third_auto": "Fifth Third",
    "ford_credit_auto_owner": "Ford Credit",
    "gm_financial_consumer": "GM Financial",
    "honda_auto": "Honda",
    "hyundai_auto": "Hyundai",
    "mercedes_benz_auto": "Mercedes-Benz",
    "nissan_auto": "Nissan",
    "porsche_financial_auto": "Porsche",
    "santander_drive": "Santander",
    "toyota_auto": "Toyota",
    "usaa_auto": "USAA",
    "volkswagen_auto_loan": "Volkswagen",
    "world_omni_auto": "World Omni",
    "world_omni_select": "World Omni Select",
}
NOT_A_POOL = re.compile(r"_(llc|corp|inc)_\d+$|leas", re.IGNORECASE)


@dataclass(frozen=True)
class Source:
    """One pool in the copy. The mark changes when a file is added or changed."""

    cik: int
    lender: str
    name: str
    place: str
    files: list[str]
    size: int
    mark: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def lender_of(name: str) -> str | None:
    if NOT_A_POOL.search(name):
        return None
    low = name.lower()
    return next((lender for start, lender in LENDERS.items() if low.startswith(start)), None)


def find_pools(web: Web) -> list[Source]:
    """All car loan pools. If one is there twice, the one that changed last is used."""
    newest: dict[int, tuple[str, str, str]] = {}
    url: str | None = f"{SITE}/api/datasets?author={OWNER}&limit=1000"
    while url:
        with web.open(url) as answer:
            page = json.loads(answer.read())
            link = re.search(r'<([^>]+)>; rel="next"', answer.headers.get("Link") or "")
        url = link[1] if link else None
        for entry in page:
            name = str(entry["id"]).split("/")[1]
            number = re.search(r"_0*(\d+)$", name)
            lender = lender_of(name)
            if number and lender:
                found = (str(entry["lastModified"]), name, lender)
                newest[int(number[1])] = max(newest.get(int(number[1]), found), found)
    with ThreadPoolExecutor(8) as pool:
        sources = list(pool.map(lambda item: _files(web, *item), sorted(newest.items())))
    return [source for source in sources if source.files]


def _files(web: Web, cik: int, found: tuple[str, str, str]) -> Source:
    _, name, lender = found
    url: str | None = f"{SITE}/api/datasets/{OWNER}/{name}/tree/main?recursive=true&limit=1000"
    files: list[tuple[str, int, str]] = []
    while url:
        with web.open(url) as answer:
            page = json.loads(answer.read())
            link = re.search(r'<([^>]+)>; rel="next"', answer.headers.get("Link") or "")
        url = link[1] if link else None
        files += [
            (entry["path"], int(entry["size"]), entry["oid"])
            for entry in page
            if re.fullmatch(r"\d{18}/[^/]+\.parquet", entry["path"])
        ]
    files.sort()
    mark = hashlib.sha256(repr(files).encode()).hexdigest()[:16]
    title = re.sub(r"_0*\d+$", "", name).replace("_", " ")
    size = sum(size for _, size, _ in files)
    return Source(cik, lender, title, name, [path for path, _, _ in files], size, mark)


def read_filings(web: Web, source: Source) -> list[Filing]:
    """Download and read every loan file of a pool. Files with notes only are skipped."""

    def one(path: str) -> Filing | None:
        with tempfile.TemporaryDirectory() as folder:
            url = f"{SITE}/datasets/{OWNER}/{source.place}/resolve/main/{path}"
            raw = read_copy(web.save(url, Path(folder) / "file.parquet"))
            return None if raw is None else Filing(path[:18], None, tidy(raw))

    with ThreadPoolExecutor(4) as pool:
        return [filing for filing in pool.map(one, source.files) if filing and filing.loans.height]
