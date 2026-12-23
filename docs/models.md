# Models

This page explains the models and how they are tested. The numbers are in [Results](results.md).

## The monthly move model

Every month each open loan is in one of five groups: on time or one of four [late bands](glossary.md#late-band). The model gives each loan its chances for next month: stay, move to another group, [default](glossary.md#default) or be paid off. Total cash, defaults and losses come from adding up these moves.

**What it learns from.** Public US car loans, one row for a loan and a month, with what happened in the month after. [Where the data comes from](data.md).

**What it looks at.** Two kinds of facts:

| Loan facts, the same or new only with new data | Time facts, which move as the forecast moves on |
|---|---|
| Credit score, interest rate, length of the loan, loan against the value of the car, monthly payment and balance against the first balance, how late it was in the last 3 and 12 months, what was paid lately, months the due date was moved | How late the loan is, loan age, months left, how far ahead the month is, month of the year |

It never uses a place, age, sex or anything else about the person.

The economy is not one of the facts. The filings start in 2017, and in those years unemployment made one large jump, in 2020, when help from the state kept many borrowers paying. A model would learn from it that a crisis is good for loans. So the effect of unemployment comes from a longer history of US banks and is added on top. [Decision 8](decisions/0008-unemployment-effect.md).

**How it learns.** [XGBoost](https://xgboost.readthedocs.io), which adds up many small decision trees. [Why XGBoost](decisions/0015-train-with-xgboost.md).

**The split.** No tree may use both kinds of facts. So the score of a loan is one part from the loan facts, worked out once, and one part from time, which is a small table. This is what makes 100,000 loans fast in a browser. The results page shows how much accuracy the split costs.

**Order.** With all else equal, a loan that is later can never come out safer. If the trees say so because of luck, the two groups are averaged.

**Money.** The model gives chances. How much is paid with each move, and what comes back after a default, are averages from the same public loans. For the forecasts of public pools, both are fitted to the last six months of the pool.

## Your own loans

A new user gets the public model as it is. As your own history grows, your own moves correct it. [How the correction works](how-it-works.md#the-built-in-model). With a year of history or more, you can also [train a model of your own](run-it-yourself.md#train-a-model-of-your-own) on your computer. It is kept only if it is better.

## A second model that is not used

We also trained a small [neural network](glossary.md#neural-network) that reads the last 12 months of each loan one by one. It learns from the same loans and is scored on the same months. It would replace the model above only if it were clearly better, because it is harder to explain and slower in a browser. The scores are in [Results](results.md).

## Small business loans

The small business model comes from US loans backed by the SBA. Those files show the start and the end of a loan, but no months in between. So this model knows only how often loans of an age and a time left fail or are paid off early. For late loans it uses the steps of the car loan model. Treat it as a rough start until you have your own history.

## Simple methods

A model is only useful if it beats simple methods. We compare it with three of them, on the same pools and months:

| Method | What it does |
|---|---|
| Average moves | Takes the average monthly moves over the whole history of the pool and moves the pool forward with them |
| Last three months | The same, with the last three months only |
| Loss curve | Follows the usual path of older pools of the same lender, moved up or down to fit the pool so far. With fewer than two older pools, all lenders are used |

## How the test works

- Files come out about two weeks after a month ends. So a forecast made in June may use files up to April, and covers June and the months after.
- For each year from 2019 the model is trained again, on what was known when that year began. It never sees the year it is tested on.
- A forecast is made every second month for each pool, for the next 1, 3, 6 and 12 months. Pools with less than 10% of their loans left are skipped, because those are often bought back whole.
- For speed, the test follows at most 6,000 on-time loans of each pool, picked at random and scaled up. All late loans are followed.

## What the model cannot do

- It has learned from loans in public car loan pools. Loans that a bank keeps, or loans in other countries, may behave in another way.
- It has seen one large shock, in 2020, when lenders and the state helped borrowers. It has not seen a long recession.
- It does not know why a borrower pays or not. So it cannot say that a call or a letter would have changed the result. For that, use the [random group test](how-it-works.md#11-does-contact-help).
