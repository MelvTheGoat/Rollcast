# 13. Start from a built-in model

Date: 23 December 2026. This replaces points 2 and 3 of [decision 7](0007-mix-with-a-starting-table.md).

## Decision

1. For monthly files, the user's own moves are mixed with a built-in model instead of the starter table. The model has the weight of 40 loans in each group.
2. There are two models: US car loans, and US small business loans. The loan type in the file picks one. If neither fits, the car loan model is used and the result says so.
3. A file without history now gets a forecast. It is marked as not tested on the user's loans.
4. Weekly files get no built-in model, because nothing public shows weekly loans.
5. The user can switch the model off.

## Why

- The starter table was a guess. The model learned from real loans, so it is a better start for a small file.
- The user's own loans still win quickly. With 400 late loans in a group, the model has less than a tenth of the weight there.
- The model can tell loans in the same group apart. That matters for the list of late loans.

## What it costs us

- A lender with loans of another kind and little history gets a forecast that leans on US car loans. The page says so next to the result.
- The small business model takes the steps from on time to very late from car loans, because the SBA files do not show them. Only the level and the effect of loan age come from small business loans.
