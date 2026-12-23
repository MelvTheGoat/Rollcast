# Glossary

Finance and model words used in Rollcast, each in a line or two.

## 30, 60, 90 days late

How long a payment has been missed. Lenders group late loans into these bands.

## ABS-EE

The form that lenders in the US use to file loan-by-loan data for loans sold to the public.

## Backtest

A test on the past. We hide some months, forecast them, and compare with what really happened.

## Balance

The amount the borrower still owes, before future interest.

## Baseline

A simple method that a model must beat. If the model does not beat it, the model is not worth using.

## Basis point

One hundredth of one percent. 50 basis points is 0.5%.

## Built-in model

A model that comes with Rollcast and learned from public loans. It fills in what your own history cannot show yet.

## CECL

The US accounting rule for loan losses. It asks for the loss expected over the whole life of each loan.

## Challenger

A second model that we test next to the main one, to see if the main one is still the best choice.

## Charge-off

When a lender accepts that a loan will probably not be repaid and removes it from its books as a loss.

## Collateral

Something of value that backs a loan, such as a car. The lender can sell it if the loan is not repaid.

## Cure

When a late loan catches up and is on time again.

## Days past due

The number of days since the oldest missed payment was due. Also called days late.

## Default

When a loan is treated as failed. In Rollcast the user sets the rule. The usual rule is 90 or 120 days late.

## Discounting

Turning future money into its value today. Money that arrives later is worth less now.

## Drift

When new data slowly stops looking like the data a model learned from.

## Exposure at default

The amount owed at the moment a loan defaults.

## Extension

When a lender lets a borrower skip or delay a payment. It can make a late loan look on time.

## Hash

A short code worked out from a file. If the file changes at all, the code changes too.

## IFRS 9

The accounting rule for loan losses used in most countries. It puts each loan in one of three stages.

## Late band

A group of loans that are late by a similar number of days, such as 30 to 59 days.

## Lifetime loss

The loss expected from today until the loan ends.

## Loan-level data

Data with one row for each loan, not only totals.

## Loss given default

The share of the balance that is lost after a default, once recoveries are counted.

## MCP server

A small program that gives an AI assistant tools to work with. MCP is short for Model Context Protocol, a public standard.

## Monthly snapshot

A copy of the loan list as it was at the end of one month.

## Neural network

A model made of many small sums in layers. It can find patterns by itself, but it is hard to say why it gives an answer.

## Net loss

Money lost on defaults, less money recovered later.

## ONNX

A common file format for trained models. It lets a model trained in Python run in a web browser.

## Pool

A group of loans that is measured, or sold, together.

## Prepayment

When a borrower pays more than planned, or pays the whole loan off early.

## Probability of default

The chance that a loan defaults within a set time, such as 12 months.

## Provision

Money set aside today for losses expected later. Also called the allowance.

## Random group test

Late loans are split by chance into a group that is contacted and one that waits. The difference between the two shows the real effect of the contact.

## Range

Two numbers that the real result should fall between. An 80% range should hold it about 8 times in 10.

## Recovery

Money collected after a default, for example from selling the car.

## Roll rate

The share of loans that move from one late band to the next in a month.

## Scenario

A possible path for the economy, such as a normal one or a severe one.

## Scheduled payment

The amount the borrower has agreed to pay each month or week.

## Stage 1, 2 and 3

The three groups in IFRS 9. Stage 1 loans are doing as expected and need 12 months of expected loss. Stage 2 loans are clearly riskier than at the start and need the lifetime loss. Stage 3 loans have failed or nearly failed and also need the lifetime loss.

## Table of moves

The chance that a loan in each group is in each other group one month later. Many lenders keep one in Excel.

## Trust

The legal body that holds a pool of loans after they are sold to investors.

## Vintage

Loans that started in the same period, such as the same year. For economic data, it means the numbers as they were published on a given date.

## Write-off

The same as a charge-off.
