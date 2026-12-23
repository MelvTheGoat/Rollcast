# 7. Mix the user's own moves with a starting table

Date: 23 December 2026

## Decision

1. Moves are counted from the user's own file and mixed with a starting table.
2. The starting table has the weight of 2 loans in each group. A table typed in by the user has the weight of 50.
3. With fewer than three snapshots and no typed table, there is no forecast.
4. A later group is never safer than a less late one. Groups in the wrong order are averaged.

## Why

- Without a starting table, a group with no loans in the file would have no chances at all.
- The numbers in the starting table are our own guess, not a result from data. So it gets almost no weight. 500 loans over three months already outweigh it by far.
- A forecast that comes only from our guess would look like knowledge. It is better to ask for the user's own rates.
- Rule 4 also makes sure that a worse economy never lowers losses.

## What it costs us

Someone with one file and no history must type in a table for now. When the trained models are ready, the closest one takes the place of the starting table.
