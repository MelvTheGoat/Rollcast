# 2. Take economic data from its publishers, not from FRED

Date: 22 December 2026

## Decision

We do not use FRED or ALFRED. We take each number from the body that publishes it first:

- unemployment by state and used car prices from the Bureau of Labor Statistics (BLS)
- US unemployment as first published from the Philadelphia Fed
- interest rates from the Federal Reserve's own H.15 release

## Why

We first planned to use FRED with a free key. Its [terms of use](https://fred.stlouisfed.org/legal/), read on 22 December 2026, do not allow:

- use "in connection with the development or training of any software program or system or machine learning"
- storing, caching or archiving its content, or passing a stored copy to others

Rollcast trains models and publishes the data behind them, so both rules apply. BLS says that what it publishes is in the [public domain](https://www.bls.gov/opub/copyright-information.htm).

## What it costs us

- We need a free BLS key in place of the FRED key. It must be renewed once a year. Without a key, the limit is shared by everyone on the same address, and our first test hit it.
- BLS gives today's numbers, not the numbers as first published. For used car prices we plan to use the series without seasonal adjustment, which is normally not revised.
- We have not yet found a simple file of state unemployment as first published. We will solve this when we load the economic data. If we cannot, `docs/data.md` will say so, and the forecasts will use only data that is safe to treat as known on the day.
