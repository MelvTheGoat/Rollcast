# 4. Keep Python and the website in one repo

Date: 22 December 2026

## Decision

| Folder | What it holds |
|---|---|
| `src/rollcast` | The Python package |
| `tests` | Python tests |
| `tools` | Small scripts that check the repo itself |
| `web` | The website and the browser engine |
| `docs` | All docs |
| `.github/workflows` | Scheduled jobs and checks |

New folders for data jobs and saved forecasts will be added when they are needed.

## Why

- The two engines must give the same results. In one repo, one change can update both, and one check can compare them.
- The website can read the glossary straight from the docs.

## What it costs us

The checks need both Python and Node. One `make` command hides this.
