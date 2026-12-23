# 20. Ranges with three parts

23 December 2026

## What we found

The first version of the likely range used only the ups and downs of past months. We tested it on random samples of public car loans: 500, 5,000 and 50,000 loans, with 3, 6 and 12 months in the file. The range should hold 80% of the real numbers. It held between 27% and 59%, and with three months in the file there was no range at all.

The reasons are simple. With 500 loans, one loan more or less is a big change, and the first version did not know that. And with 50,000 loans, next year is still not like last year.

## Decision

The range now adds up three parts. [How it works](../how-it-works.md#6-the-likely-range) explains them in plain words.

1. How much the months in the file differ, as before.
2. Luck with single loans. We treat each default, each early payoff and each recovery as one event that happens or not. A book with a few large loans has more luck than one with many equal loans.
3. The usual error of such forecasts, as a share of the forecast. It starts small and grows for six months. We chose the share so that the range holds 80% for the largest samples, where luck with single loans matters least.

The parts are distances, and the range uses the root of the sum of their squares.

## What we did not do

- **Copy the ranges of the public pools.** Those come from many years of forecasts of the same lenders. A user's file has no such record.
- **Make the range fit each case perfectly.** It is too wide for defaults and losses of very small books, because the results there are whole loans. We prefer too wide over too narrow.

[Results](../results.md) shows how often the ranges hold, and which share would have been right.
