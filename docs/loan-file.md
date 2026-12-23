# The loan file

This page says what a loan file needs, what the checks look for and what is done about each problem.

You can use a CSV, Excel or Parquet file. It has one row for each loan. If it holds history, it has one row for each loan and each month or week.

**Leave out names, contact details, age and sex.** Rollcast does not need them. If it sees such a column, it does not use it and tells you.

## A small example

| Loan ID | Snapshot Date | Balance | Days Late | Interest Rate | Scheduled Payment | End Date |
|---|---|---|---|---|---|---|
| A-1 | 2026-10-31 | 5000.00 | 0 | 12.5 | 240.00 | 2028-10-31 |
| A-1 | 2026-11-30 | 4812.08 | 0 | 12.5 | 240.00 | 2028-10-31 |
| A-2 | 2026-10-31 | 900.00 | 45 | 18.0 | 95.00 | 2027-08-31 |
| A-2 | 2026-11-30 | 900.00 | 75 | 18.0 | 95.00 | 2027-08-31 |

## How much history helps

| Snapshots in the file | What Rollcast can do |
|---|---|
| 1 or 2 | Use a built-in model, or move rates that you type in. The result is not tested on your loans |
| 3 or more | Learn from your own loans |
| 6 or more | Also test itself on your past months |

History should include loans that were paid off or written off, at least once after it happened. If a loan just leaves the file, we have to guess why. The checks below say how.

## Columns

Your columns can have other names. Rollcast guesses which is which, and you can fix it. It knows common English names and short forms such as "Bal." or "Mos. Left", and some names in German, French, Spanish, Portuguese, Italian and Dutch. If no column has the days late, but the status says "30-59 days past due", it uses the status for both.

<!-- table: columns -->

| Column | Name | Need | Meaning | Names we know, for example |
| --- | --- | --- | --- | --- |
| `loan_id` | Loan ID | Needed | A code that is different for each loan and stays the same each month. | loan id, loan number, loan ref, loan reference |
| `snapshot_date` | Snapshot date | Needed when the file has more than one date | The date the row describes. Needed when the file holds more than one month or week. | snapshot date, snapshot, as of date, as of |
| `balance` | Balance | Needed | The amount still owed on the snapshot date, without future interest. | balance, current balance, outstanding balance, balance outstanding |
| `days_late` | Days late | Needed | Days since the oldest missed payment was due. 0 means on time. | days late, days past due, dpd, days overdue |
| `interest_rate` | Interest rate | Needed | The yearly rate the borrower pays. | interest rate, rate, apr, annual rate |
| `scheduled_payment` | Scheduled payment | Needed | The payment that is due each month or week. | scheduled payment, scheduled payment amount, reporting period scheduled payment amount, monthly payment |
| `end_date` | End date | One of these three is needed | The date the last payment is due. | end date, maturity date, maturity, loan end date |
| `months_left` | Months left | One of these three is needed | Months until the last payment is due. | months left, months remaining, remaining months, remaining term |
| `weeks_left` | Weeks left | One of these three is needed | Weeks until the last payment is due. | weeks left, weeks remaining, remaining weeks, weeks to maturity |
| `start_date` | Start date | Useful | The date the loan began. | start date, origination date, origination, disbursement date |
| `original_amount` | Original amount | Useful | The amount lent at the start. | original amount, original balance, original loan amount, original principal |
| `credit_score` | Credit score | Useful | The latest credit score. Any scale works if all loans use the same one. | credit score, score, fico, fico score |
| `collateral_value` | Collateral value | Useful | What the asset behind the loan is worth, such as a car. | collateral value, vehicle value, vehicle value amount, security value |
| `product_type` | Product type | Useful | The kind of loan, such as car, business or personal. | product type, product, loan type, product name |
| `region` | Region | Useful | State or region. Used only to look up local unemployment, never to rank who gets contacted. | region, state, obligor geographic location, borrower state |
| `currency` | Currency | Useful | The currency code, such as USD or NGN. One file must use one currency. | currency, currency code, ccy, curr |
| `lender_status` | Lender status | Useful | What your system says about the loan, such as active, paid off or written off. | status, loan status, account status, contract status |
| `amount_paid` | Amount paid | Useful | What the borrower really paid since the snapshot before. | amount paid, actual payment, payment received, payments received |
| `charged_off_amount` | Charged-off amount | Useful | The amount written off since the snapshot before. | charged off amount, charge off amount, charged off principal amount, chargeoff amount |
| `recovered_amount` | Recovered amount | Useful | The amount collected after a default since the snapshot before. | recovered amount, recovery amount, amount recovered, amounts recovered |
| `payments_extended` | Payments extended | Useful | How many payments were moved to later since the snapshot before. | payments extended, payment extension, payment extended number, extension |

<!-- end -->

The full list of names we know is in [`columns.json`](../src/rollcast/spec/columns.json).

## How values are read

- Titles above the table, empty lines and a total row at the end are fine.
- Numbers may have currency signs, spaces, thousands marks or brackets for minus.
- Dates may be written as 2026-11-30, 30/11/2026, 11/30/2026, 30.11.26 or 30 Nov 2026. A month such as 2026-11 means its last day.
- Days late may be a band, such as "31-60". The first day of the band is used, so the loan may be later than we think.
- If a file has more than one sheet, the largest one is used.

Some values can be read in more than one way. Rollcast looks for signs in the file and shows its choice. You can change each one:

<!-- table: options -->

| Option | Meaning | Choices | If there is no sign |
| --- | --- | --- | --- |
| `date_order` | Order of day and month in dates such as 03/04/2026. | `day_first`, `month_first` | `day_first` |
| `decimal_mark` | The mark before the decimals. | `.`, `,` | `.` |
| `rate_unit` | percent means 12.5 is 12.5%. fraction means 0.125 is 12.5%. | `percent`, `fraction` | `percent` |
| `rate_period` | The time the interest rate covers. | `year`, `month`, `week` | `year` |
| `days_late_unit` | payments means the column counts missed payments, not days. | `days`, `payments` | `days` |
| `payment_every` | How often the scheduled payment is due. | `week`, `two_weeks`, `month`, `quarter` | `month` |
| `empty_days_late` | What an empty days late value means. | `on_time`, `leave_out` | `on_time` |

<!-- end -->

You can save the matches and these options as a small file and use it again next month. Its format is in [`mapping.schema.json`](../src/rollcast/spec/mapping.schema.json).

## Loan statuses

Each row gets one status. The [settings](settings.md) can change the days.

<!-- table: statuses -->

| Status | Monthly loans | Weekly loans | Meaning |
| --- | --- | --- | --- |
| `on_time` | On time | On time | Not late, or late by less than the first late band. |
| `late_1` | 30 to 59 days late | 7 to 13 days late | In the first late band. |
| `late_2` | 60 to 89 days late | 14 to 29 days late | In the second late band. |
| `late_3` | 90 to 119 days late | 30 to 59 days late | In the third late band. |
| `late_4` | 120 or more days late | 60 or more days late | In the last late band, but not yet a default. |
| `default` | Default | Default | Marked as failed by the lender, or late by the default limit or more. |
| `paid_off` | Paid off | Paid off | Nothing is owed any more. |

<!-- end -->

- If your file says that a loan is written off, or has a charged-off amount, it is a default whatever the days late are.
- After a default, a loan stays in default. Money that comes in later counts as a recovery.

## Checks

Each problem is listed with its row numbers and the money involved. Row numbers match what you see in Excel.

<!-- table: checks -->

### Problems that stop the work

Rollcast cannot go on until this is fixed.

| Problem | Why it matters | What we do |
| --- | --- | --- |
| The file has no loans | There are no rows under the column names. | Nothing could be read. |
| A needed column is not matched | Loan ID, balance, days late, interest rate, scheduled payment and one of end date, months left or weeks left are needed. | Match the column, or add it to the file. |
| The date of the file is not known | Every row must describe a known date. | Match a snapshot date column, or type in the report date. |
| A needed column has no values that can be read | The column is matched, but every value is empty or not understood. | Check the column that is matched, or fix it in the file. |
| The file has more than one currency | Amounts in different currencies cannot be added up. | Split the file, one currency in each. |
| No rows are left after the checks | Every row was left out. | Fix the problems listed and try again. |

### Rows that are left out

The rows are not used.

| Problem | Why it matters | What we do |
| --- | --- | --- |
| Total row | A row that adds up the others would count every loan twice. | The row was left out. |
| No loan ID | Without an ID, a loan cannot be followed from month to month. | The row was left out. |
| No snapshot date | The date is empty or cannot be read. | The row was left out. |
| No balance | The balance is empty or cannot be read. | The row was left out. |
| Row after the report date | The forecast may use only what was known on the report date. | The row was left out. |
| Same loan twice, with the same values | The loan ID appears more than once on the same date. | The first row was kept and the others were left out. |
| Same loan twice, with different values | The loan ID appears more than once on the same date and the rows do not agree. Please check which one is right. | The first row was kept and the others were left out. |
| More than one snapshot in the same month or week | Rollcast works with one snapshot for each time step. | Only the latest snapshot in each month or week was kept. |

### Values that are changed

A value was changed or worked out.

| Problem | Why it matters | What we do |
| --- | --- | --- |
| Value that cannot be read | The text is not a number or a date. | The value was treated as empty. |
| Balance below zero | This often means that the borrower paid too much. | The balance was set to 0. |
| No days late | Many systems leave this empty for loans that are on time. If yours does not, change the setting for empty days late. | The loan was treated as on time. |
| Days late below zero | This often means that the borrower paid ahead. | Days late was set to 0. |
| No interest rate | If the product type is empty, the middle rate of the file was used. | The loan's own earlier rate was used. If there was none, the middle rate of the same product type was used. |
| Interest rate that makes no sense | The rate is below 0% or above 1,000% a year. | The rate was treated as empty. |
| No scheduled payment | The payment is empty, 0 or below 0. | The loan's own earlier payment was used. If there was none, it was worked out from the balance, the rate and the time left. |
| No end date or time left | If that was not possible, the middle time left of the file was used. | The loan's own earlier end date was used. If there was none, the time left was worked out from the balance, the rate and the payment. |
| End date has passed but money is still owed | The loan should have ended before the snapshot date. | The loan was taken to go on with its scheduled payment until nothing is owed. |
| Start date after the snapshot date | A loan cannot be in the file before it starts. | The start date was treated as empty. |
| End date before the start date | One of the two dates must be wrong. | The start date was treated as empty. |
| Credit score that makes no sense | The score is 0 or less, or above 1,000. | The score was treated as empty. |
| Same charge-off in more than one month | Some systems repeat the amount each month. Counting it again would overstate losses. | Only the first one was counted. |
| Marked as paid off but money is still owed | Your system says the loan is closed, so the mark was trusted. | The balance was set to 0. |
| Late loan that left the file | The loan was very late when last seen and is not in the next snapshot. It has no mark that says why. | The loan was counted as a default. |
| Loan that left the file | The loan was not very late when last seen and is not in the next snapshot. It has no mark that says why. | The loan was counted as paid off. |

### Notes

Nothing was changed. Please look at it.

| Problem | Why it matters | What we do |
| --- | --- | --- |
| Month or week with no snapshot | The history has a hole in it. | Moves across the gap are not used for learning. |
| Lender status that was not understood | The words do not match any known status. | Days late was used instead. |
| Dates could be day first or month first | No date in the file shows which one it is. Please check the setting. | Day first was used. |
| Payment does not cover the interest | The balance would grow each month. The rate or the payment may be wrong. | Nothing was changed. |
| Balance far above the original amount | The balance is more than 1.5 times the amount lent. | Nothing was changed. |
| Late for longer than the loan has existed | Days late or the start date may be wrong. | Nothing was changed. |
| Balance grew by more than a tenth | The balance rose by more than 10% since the snapshot before. It may be a new loan under an old ID. | Nothing was changed. |
| Column that may hold personal data | Rollcast does not need names, contact details, age or sex. It is safer to remove them from the file. | The column was not used. |

<!-- end -->

## Sample files

Three sample files let you try the tool first. They are made by [a script](../tools/make_samples.py). They are not real loans, and the chances behind them are our own choices.

| File | Loans | Dates | What is special |
|---|---|---|---|
| [Car loans](../web/public/samples/sample-car-loans.csv) | US dollars | 18 months | Month-first dates, repeated charge-offs |
| [Business loans](../web/public/samples/sample-business-loans.xlsx) | Euros | 15 months | Excel, with a title above and a total below |
| [Personal loans](../web/public/samples/sample-personal-loans.csv) | South African rand | 30 weeks | Weekly payments, decimal commas |

Each file has a few mistakes on purpose, so you can see the checks at work.

## Known limits

- One file must use one currency.
- Credit cards and other loans with no end date are not covered.
- Interest is taken as charged on the balance that is left. Loans with flat interest, worked out on the first amount, will look cheaper than they are.
- Snapshots four times a year or less often are too far apart to learn monthly moves.
