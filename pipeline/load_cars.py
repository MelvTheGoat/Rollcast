"""Load US car loan pools, clean them and save them as Parquet.

plan   find the pools that are new or changed, and split them into parts of equal size
load   load the pools of one part
join   put the totals of all parts together
"""

import argparse
import json
import os
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import polars as pl

from pipeline.car_copy import Source, find_pools, read_filings
from pipeline.car_pool import clean_pool
from pipeline.web import Web

AGENT = "rollcast"
# Without an account the site allows 500 lists in 5 minutes, and there are more than 500 pools.
LISTING = 1.5  # requests a second
FILES = 3.0  # requests a second for each pool. The limit is 3,000 files in 5 minutes
# Raise this when the cleaning changes, so every pool is loaded again.
VERSION = 6
PACK: dict[str, Any] = {"compression": "zstd", "compression_level": 9}


def copy_web(per_second: float = FILES) -> Web:
    return Web(AGENT, per_second)


def plan(done: Path | None, parts: int, only: str | None) -> dict[str, Any]:
    """Skip pools that were loaded from the same files with the same version of the cleaning."""
    old = json.loads(done.read_text()) if done and done.exists() else {}
    pools = [p for p in find_pools(copy_web(LISTING)) if not only or only.lower() in p.name.lower()]
    due = [p for p in pools if old.get(str(p.cik), {}).get("mark") != f"{VERSION}-{p.mark}"]
    split: list[list[Source]] = [[] for _ in range(parts)]
    for pool in sorted(due, key=lambda p: -p.size):
        min(split, key=lambda part: sum(p.size for p in part)).append(pool)
    print(f"{len(pools)} pools, {len(due)} to load, {sum(p.size for p in due) / 1e9:.1f} GB")
    return {"parts": [[pool.as_dict() for pool in part] for part in split if part]}


def load_pool(source: Source, out: Path) -> dict[str, Any]:
    filings = read_filings(copy_web(), source)
    pool = clean_pool(filings)
    label = {"cik": pl.lit(source.cik, pl.Int32), "lender": pl.lit(source.lender)}
    pool.facts.write_parquet(out / "facts" / f"facts-{source.cik}.parquet", **PACK)
    pool.months.write_parquet(out / "months" / f"months-{source.cik}.parquet", **PACK)
    for name, table in (("totals", pool.totals), ("moves", pool.moves)):
        columns = [*label, *table.columns]
        table.with_columns(**label).select(columns).write_parquet(
            out / name / f"{source.cik}.parquet"
        )
    entry = {
        "name": source.name,
        "lender": source.lender,
        "mark": f"{VERSION}-{source.mark}",
        "loans": pool.facts.height,
        "rows": pool.months.height,
        "first_month": str(pool.totals["month"].min())[:7],
        "last_month": str(pool.totals["month"].max())[:7],
        "notes": pool.notes,
    }
    (out / "notes" / f"{source.cik}.json").write_text(json.dumps(entry, indent=1) + "\n")
    return entry


def load(sources: list[Source], out: Path, workers: int) -> int:
    for name in ("facts", "months", "totals", "moves", "notes"):
        (out / name).mkdir(parents=True, exist_ok=True)
    failed = 0
    # New processes give their memory back after a few pools.
    with ProcessPoolExecutor(workers, get_context("spawn"), max_tasks_per_child=4) as runner:
        jobs = {runner.submit(load_pool, source, out): source for source in sources}
        for job in as_completed(jobs):
            source = jobs[job]
            try:
                entry = job.result()
                print(
                    f"{source.name}: {entry['loans']} loans, to {entry['last_month']}", flush=True
                )
            except Exception:
                failed += 1
                print(f"::warning::{source.name} could not be loaded", flush=True)
                traceback.print_exc()
    return failed


def join(folder: Path, old: Path | None, out: Path) -> None:
    """Put new pools next to the pools that did not change."""
    out.mkdir(parents=True, exist_ok=True)
    pools: dict[str, Any] = {}
    if old and (old / "pools.json").exists():
        pools = json.loads((old / "pools.json").read_text())
    new = {path.stem: json.loads(path.read_text()) for path in folder.rglob("notes/*.json")}
    for name in ("totals", "moves"):
        tables = [pl.read_parquet(path) for path in sorted(folder.rglob(f"{name}/*.parquet"))]
        if old and (old / f"{name}.parquet").exists():
            kept = pl.read_parquet(old / f"{name}.parquet")
            loaded = [int(cik) for cik in new]
            tables.append(kept.filter(~pl.col("cik").is_in(loaded)))
        table = pl.concat(tables, how="diagonal").sort("cik", "month")
        table.write_parquet(out / f"{name}.parquet", **PACK)
    pools = dict(sorted((pools | new).items(), key=lambda item: int(item[0])))
    (out / "pools.json").write_text(json.dumps(pools, indent=1) + "\n")
    print(f"{len(new)} pools were loaded now, {len(pools)} in total")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    jobs = parser.add_subparsers(dest="job", required=True)
    one = jobs.add_parser("plan")
    one.add_argument("--done", type=Path)
    one.add_argument("--parts", type=int, default=20)
    one.add_argument("--only")
    one.add_argument("--out", type=Path, default=Path("work/plan.json"))
    two = jobs.add_parser("load")
    two.add_argument("--plan", type=Path, default=Path("work/plan.json"))
    two.add_argument("--part", type=int, required=True)
    two.add_argument("--out", type=Path, default=Path("work/cars"))
    two.add_argument("--workers", type=int, default=min(3, os.cpu_count() or 1))
    three = jobs.add_parser("join")
    three.add_argument("--folder", type=Path, default=Path("work/cars"))
    three.add_argument("--old", type=Path)
    three.add_argument("--out", type=Path, default=Path("work/joined"))
    options = parser.parse_args()
    if options.job == "plan":
        options.out.parent.mkdir(parents=True, exist_ok=True)
        options.out.write_text(json.dumps(plan(options.done, options.parts, options.only)))
    elif options.job == "load":
        part = json.loads(options.plan.read_text())["parts"][options.part]
        failed = load([Source(**entry) for entry in part], options.out, options.workers)
        return 1 if failed > len(part) / 2 else 0
    else:
        join(options.folder, options.old, options.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
