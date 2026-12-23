# Track record

Anyone can say that a forecast would have worked. So we save each forecast before the results are known, and never change it.

## What is saved

The folder [`track-record/forecasts`](../track-record/forecasts) has one file for each day on which forecasts were made. It covers every public US car loan pool that still files reports and has more than 10% of its loans left. For each pool it holds the cash, defaults and net losses expected in the next 1, 3, 6 and 12 months, with a range that should hold the result 80% of the time. The first month in the total is the month in which the forecast was made.

| Field | Meaning |
|---|---|
| `made_on` | The day of the forecast |
| `previous_fingerprint` | The [fingerprint](glossary.md#hash) of the file before it. The first file has zeros |
| `first_month` | The first month that is forecast |
| `pools[].cik` | The number of the pool at the SEC. You can look it up in [EDGAR](https://www.sec.gov/search-filings) |
| `pools[].data_to` | The newest month that was known for this pool |
| `pools[].balance` | Money owed in that month, in USD |
| `pools[].cash`, `defaults`, `net_losses` | The method, the forecast for each horizon, its range, and what the other methods said |

Cash and net losses are in USD. Defaults are numbers of loans.

## How you can check that nothing was changed

1. Each file holds the fingerprint of the one before it. If someone changes an old file, its fingerprint changes and the next file no longer fits.
2. Each file is added in a commit. The commit time on GitHub shows that the forecast came first.
3. A [check](../.github/workflows/checks.yml) runs on every change. It fails if a file was ever changed or deleted, or if the chain is broken.

To check it yourself:

```bash
uv run python -m pipeline.track_record check
```

## Pages and files

The site has a page for each pool, with every saved forecast next to the result and the error of a simple method. Other pages show the biggest misses and the state of the project. All of it comes from plain JSON files, which anyone can use:

| File | What it holds |
|---|---|
| `track-record/pools/index.json` | All pools with their state and the newest forecast |
| `track-record/pools/<number>.json` | One pool: its months, its saved forecasts with results, and the test on its past |
| `track-record/forecasts/<day>.json` | The forecasts of that day. Never changed |
| `track-record/scores/<day>.json` | What really happened. This file grows as results arrive |
| `track-record/summary.json` | How large the errors are, and how often the range held the result |
| `track-record/misses.json` | The biggest misses and what changed in those months |
| `track-record/status.json` | The last look for problems |

## What a miss looks like

Forecasts will be wrong, and the results stay here when they are. When real numbers arrive, each forecast is scored against them, next to the simple methods. [Results](results.md) shows how past forecasts did in a test on old data. That test is weaker proof than this record, because we knew the past when we built the methods.
