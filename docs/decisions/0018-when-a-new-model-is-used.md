# 18. When a new model is used

23 December 2026

## The question

The car loan model is trained again four times a year. A new model can be worse than the old one: by luck, or because of a fault in the data. Who decides if it is used?

## Decision

A script decides, with fixed limits. The new model must pass every check. If one fails, the old model stays and the job is marked as failed.

| Check | Limit |
|---|---|
| Accuracy against the simple method | In the last 24 months, the error for cash, defaults and net losses is not larger |
| Accuracy against the model in use | On the same pools and months, the error is at most 2% larger. That much can be luck |
| Range | At least 75% of the results are inside a range that should hold 80% |
| Fairness | For each group of credit scores and of loan against car value, expected defaults for each real one are within a factor of 1.35 of all loans together. Groups with fewer than 200 defaults are not judged |
| Size | The file for the browser is at most 2 MB |

The limits are in `pipeline/promote.py`.

## Why these groups

The model never uses a place, age or sex, and the public files do not hold age or sex. So we cannot test those. We can test that borrowers with a low score, or with a large loan against the car, are not said to be riskier than they are.

## Going back

Every model that was used stays in its own release, with its tests. `uv run python -m pipeline.promote back` brings the last one back and refuses the one that was taken out.
