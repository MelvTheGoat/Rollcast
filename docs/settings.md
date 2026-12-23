# Settings

Every forecast uses these settings. You can change each one. The settings used are always saved with the result.

A settings file only needs the lines you want to change. For example:

```json
{ "steps": 24, "recovery": { "share": 0.35, "steps": 18 } }
```

## General settings

<!-- table: settings -->

| Setting | Meaning | Allowed | Monthly start | Weekly start |
| --- | --- | --- | --- | --- |
| `report_date` | The date the forecast starts from, as YYYY-MM-DD. Empty means the latest snapshot in the file. | a date | empty | empty |
| `time_step` | Length of one step in the forecast. | `month`, `week` | `month` | `week` |
| `steps` | How many steps to forecast. | 1 to 60 | `12` | `26` |
| `late_bands` | Days late at which each of the four late bands starts. They must rise. | 1 to 720 each | `[30, 60, 90, 120]` | `[7, 14, 30, 60]` |
| `default_days` | A loan this many days late counts as a default, even if the lender has not marked it. Must be above the last late band. | 2 to 1080 | `180` | `90` |
| `gone_default_days` | A loan that leaves the file with no mark counts as a default if it was this many days late or more when last seen. Otherwise it counts as paid off. | 1 to 1080 | `90` | `30` |
| `range` | How often the real value should fall inside the range. 0.8 means 8 times in 10. | 0.5 to 0.99 | `0.8` | `0.8` |
| `typed_moves` | Your own chances to move, one row for each open status, in the order on time, the four late bands. The columns are the same five, then default, then paid off. Each row adds up to 1. Empty means learn them from the file. | any | empty | empty |
| `built_in_model` | The model that fills in what your own history cannot show. car_loans learned from US car loans, and small_business from US small business loans. auto picks the one that fits the loan types in the file, or car_loans if neither does. none uses only your own loans. Your own table of moves takes its place. It works with monthly steps only. | `auto`, `car_loans`, `small_business`, `none` | `auto` | `none` |
| `unemployment_effect` | How much defaults rise for each extra point of unemployment. 0.15 means about 15%. | 0 to 1 | `0.15` | `0.15` |
| `recovery.share` | Share of the balance at default that comes back later. Empty means learn it from the file. | 0 to 1 | empty | empty |
| `recovery.steps` | Steps over which the money comes back. Empty means learn it from the file. | 1 to 120 | empty | empty |
| `provision.style` | ifrs9 uses three stages. cecl uses the lifetime loss for every loan. | `ifrs9`, `cecl` | `ifrs9` | `ifrs9` |
| `provision.stage_2_days` | Days late at which a loan moves to stage 2. | 1 to 30 | `30` | `30` |
| `provision.stage_3_days` | Days late at which a loan moves to stage 3. | 2 to 90 | `90` | `90` |
| `provision.discount` | loan_rate turns later losses into today's money at the loan's own rate. none leaves them as they are. | `loan_rate`, `none` | `loan_rate` | `loan_rate` |

<!-- end -->

`typed_moves` holds your own chances to move. It has five rows: on time, then the four late bands. Each row has seven numbers: the chance to be on time, in each of the four bands, in default and paid off after one step. Each row adds up to 1. [Decision 7](decisions/0007-mix-with-a-starting-table.md) explains how it is mixed with your own history.

The start value for `unemployment_effect` comes from US bank data. See [decision 8](decisions/0008-unemployment-effect.md).

Why default starts at 180 days for monthly loans is explained in [decision 6](decisions/0006-when-is-a-loan-in-default.md).

## Scenarios

<!-- table: scenarios -->

| Setting | Meaning | Base | Adverse | Severe |
| --- | --- | --- | --- | --- |
| `id` | Short name with no spaces. | base | adverse | severe |
| `label` | Name to show. | Base | Adverse | Severe |
| `weight` | Share of the weighted result. | 0.6 | 0.3 | 0.1 |
| `unemployment_change` | Change in unemployment at its peak, in points. 2 means from 5% to 7%. | 0 | 2.75 | 5.5 |
| `recovery_change` | Change in recoveries. -0.2 means a fifth less. | 0 | -0.1 | -0.2 |
| `early_payoff_change` | Change in early payoffs. -0.2 means a fifth less. | 0 | -0.1 | -0.2 |

<!-- end -->

The severe rise in unemployment is 5.5 points. It comes from the Federal Reserve's [2026 severely adverse scenario](https://www.federalreserve.gov/supervisionreg/dfa-stress-tests-2026.htm), where the US rate goes from 4.5% at the end of 2025 to 10.0% in the third quarter of 2027. The adverse case is half of that.

The weights and the changes in recoveries and early payoffs are our own starting values, not facts. Agree your own with your accountant.
