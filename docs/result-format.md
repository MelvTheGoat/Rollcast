# Result format

Every forecast gives one JSON result in this shape. The website, the reports and the Python package all use it. The exact rules are in [`result.schema.json`](../src/rollcast/spec/result.schema.json), and there is [a small example](../tests/cases/result.json).

Money is in the currency of the loan file. Shares and chances go from 0 to 1.

<!-- table: result -->

| Field | Meaning |
| --- | --- |
| `version` | Version of this format. |
| `rollcast_version` | Version of Rollcast that made the result. |
| `book` | What was in the file. |
| `book.report_date` | The date the forecast starts from. |
| `book.time_step` | Length of one step. |
| `book.currency` | Currency code, if known. |
| `book.loans` | Open loans on the report date. |
| `book.balance` | Money owed on the report date by open loans. |
| `book.default_balance` | Money still owed on the report date by loans that are already in default. |
| `book.snapshots` | Number of months or weeks in the file. |
| `case` | How the moves were found. no_history: one or two snapshots. some_history: three or more. full_history: a model was trained on the user's own machine. |
| `warnings` | Things the reader must know, in plain words. |
| `problems[]` | What the checks found. |
| `problems[].check` | Name of the check in checks.json. |
| `problems[].level` | How serious it is. |
| `problems[].column` | The column it is about. |
| `problems[].count` | How many rows, or how many columns or dates if it is not about rows. |
| `problems[].rows` | Row numbers in the file, at most the first 100. |
| `problems[].balance` | Money owed in these rows. Each loan is counted once, at its latest row. |
| `problems[].detail` | Extra detail, such as the column name or the date. |
| `settings` | The settings used. See settings.schema.json. |
| `moves` | How loans move between statuses in one step. |
| `moves.statuses` | Order of the rows and columns. |
| `moves.chance` | Chance to move from the row status to the column status in one step. Each row adds up to 1. |
| `moves.seen` | How many moves were seen in the user's own file, in the same layout. |
| `moves.own_weight` | How much weight the user's own loans have. 1 means only their own. |
| `moves.built_in` | The model that was mixed with the user's own loans: a built-in one, or "own" for one that the user trained. Empty if none was used. |
| `scenarios[]` | One forecast for each path of the economy. |
| `scenarios[].id` | Same id as in the settings. |
| `scenarios[].steps[].date` | Last day of the step. |
| `scenarios[].steps[].cash` | Cash from borrowers, including early payoffs and recoveries. Has `value`, `low` and `high`. |
| `scenarios[].steps[].principal` | Part of the cash that pays down open loans. |
| `scenarios[].steps[].interest` | Part of the cash that is interest. |
| `scenarios[].steps[].recoveries` | Part of the cash that comes from loans that defaulted before. Has `value`, `low` and `high`. |
| `scenarios[].steps[].defaults` | Balance of the loans that default in this step. Has `value`, `low` and `high`. |
| `scenarios[].steps[].default_count` | Expected number of loans that default in this step. |
| `scenarios[].steps[].net_loss` | Defaults less recoveries in this step. Below zero when recoveries are larger. Has `value`, `low` and `high`. |
| `scenarios[].steps[].balance` | Money still owed by open loans at the end of the step. |
| `provision` | Money to set aside for losses. |
| `provision.style` | The accounting style. |
| `provision.total` | Money to set aside, over all scenarios with their weights. |
| `provision.groups[]` | The total split by stage, or one group called all for cecl. |
| `provision.groups[].id` | The group. |
| `provision.groups[].loans` | Number of loans. |
| `provision.groups[].balance` | Money owed. |
| `provision.groups[].provision` | Money to set aside. |
| `provision.by_scenario[]` | The total if that scenario alone had full weight. |
| `provision.by_scenario[].id` | Scenario id. |
| `provision.by_scenario[].provision` | Money to set aside. |
| `backtest` | The test on the user's own past. Empty with fewer than six snapshots. |
| `backtest.hidden_steps` | How many of the latest steps were hidden. |
| `backtest.rows[].date` | Last day of the step. |
| `backtest.rows[].measure` | What was forecast. |
| `backtest.rows[].forecast` | What the forecast said. |
| `backtest.rows[].actual` | What happened. |
| `backtest.rows[].simple_method` | What the simple method said: the average share of the balance over the three steps before the test. |
| `late_loans[]` | Late loans, most money at risk first. |
| `late_loans[].loan_id` | Loan ID from the file. |
| `late_loans[].days_late` | Days late on the report date. |
| `late_loans[].balance` | Money owed. |
| `late_loans[].at_risk` | Money at risk in the next step: the chance that the loan gets worse, times the loss expected if it does. |
| `late_loans[].reasons` | Main causes in plain words. |

<!-- end -->

## Sums that always hold

A result is refused if one of these fails:

- Each row of the table of moves adds up to 1.
- Principal, interest and recoveries add up to cash.
- Defaults less recoveries is the net loss.
- The balance at the start, less principal and defaults, is the balance at the end.
- The groups of the provision add up to the total, and their balances add up to the loan book.
- A forecast lies inside its own range.
