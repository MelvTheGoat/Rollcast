# 17. Follow loans that get a new number

23 December 2026

## What we found

While making the list of the biggest misses, one pool showed 694 million USD of cash that never came in. The lender had given every loan a new number in December 2023. Our loader took the 35,904 old numbers for loans that were paid off. Five of 503 pools had such a fault. In one of them a monthly file held the loans of another, older pool.

## Decision

- Two numbers are the same loan only if the old one ends where the new one begins, the fixed facts are the same (start month, first amount, length, first rate, credit score), and the new opening balance is the old balance to the cent. In the first pool this links 35,931 of 35,940 loans. Loans that look alike are not linked.
- A month whose file holds mostly new loans that never come again is left out, like a missing month.
- A new check leaves a pool out if more than 10% of its loans are missing from one file to the next.
- All pools were loaded again, and the models trained again.

The link uses facts inside one pool only. It never looks for a person.

## The first saved forecast

The forecast file of 23 December 2026 was made before this fix. It stays as it is. None of the five pools is in it. The loss curve method looks at older pools of the same lender, so its numbers for BMW and Capital One pools may be off.
