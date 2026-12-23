# Car loan data

This page is written by a script. Do not edit it by hand. The command is at the end. [Data](data.md) says where the files come from.

## How much there is

503 pools from 26 lenders, 29,960,835 loans and 724,114,742 loan-months, from 2016-12 to 2026-11.

## Checks

Three checks look inside the files. The balance at the start of a month must be the balance at the end of the month before. Payments and charge-offs must explain how the balance changed. And no more than 10% of the loans may be missing from one file to the next. A month passes if the gap is at most 1% of the balance, and 9 of 10 months must pass. 488 of 503 pools pass and are used.

Another check, against the lenders' own monthly reports for every pool, has not run yet. It needs a contact email for the SEC. Two pools were compared by hand, and [both matched](decisions/0011-car-loans-from-a-public-copy.md).

## Pools that are left out

| Pool | Number at the SEC | Reason |
| --- | ---: | ---: |
| ALLY AUTO RECEIVABLES TRUST 2022 3 | 1954336 | the balance does not carry over from month to month, payments and charge-offs do not explain the balance, many loans are missing from one month to the next |
| Ally Auto Receivables Trust 2022 1 | 1922474 | the balance does not carry over from month to month, many loans are missing from one month to the next |
| BMW Vehicle Owner Trust 2026 A | 2143474 | fewer than three months after the first |
| Bridgecrest Lending Auto Securitization Trust 2026 4 | 2151184 | fewer than three months after the first |
| CarMax Auto Owner Trust 2026 4 | 2150706 | fewer than three months after the first |
| CarMax Select Receivables Trust 2026 C | 2150707 | fewer than three months after the first |
| Carvana Auto Receivables Trust 2026 P4 | 1999550 | fewer than three months after the first |
| Exeter Automobile Receivables Trust 2026 5 | 2162931 | only one month |
| Exeter Select Automobile Receivables Trust 2026 2 | 2153522 | fewer than three months after the first |
| Honda Auto Receivables 2026 4 Owner Trust | 2161415 | only one month |
| Hyundai Auto Receivables Trust 2026 C | 2151096 | fewer than three months after the first |
| Hyundai Auto Receivables Trust 2026 D | 2160077 | fewer than three months after the first |
| Porsche Financial Auto Securitization Trust 2026 1 | 2149768 | fewer than three months after the first |
| Toyota Auto Receivables 2026 D Owner Trust | 2099542 | fewer than three months after the first |
| World Omni Auto Receivables Trust 2026 D | 2159090 | only one month |

## Faults in the files and what we do

| Fault | How many | What we do |
| --- | ---: | ---: |
| Months that were filed again with corrections | 1,330 | The last version is used |
| Months that are missing in the public copy | 1,056 | The month after it holds two months of losses, so it is left out of all tests |
| Charge-offs with no amount | 198,396 | The balance that was left is used |
| Charge-offs repeated in later months | USD 169 million | Only the first one is counted |
| Loans that got a new number | 243,357 | Followed under the old number, if all fixed facts and the balance are the same |
| Months whose file holds the loans of another pool | 1 | Left out, like a missing month |
| Loans that leave the file with money still owed | 439,101 | Counted as paid off, or as a default if 90 or more days late when last seen |
| Loans listed that were never in the pool | 190,622 | Left out |
| Same loan twice in one month | 409 | Only one row is kept |

## By lender

Some months have no amount at all for charge-offs or for money that came back. Either there was none, or the public copy lost the column. We cannot tell, so we treat it as not known, never as zero. Lenders also differ in when they count a loan as lost and how fast they sell the car, so do not compare their losses without care.

| Lender | Pools | Used | Loans | First month | Months with no charge-offs given | Months with no recoveries given |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ally | 20 | 18 | 1,260,439 | 2017-01 | 19% | 22% |
| AmeriCredit | 21 | 21 | 1,179,807 | 2016-12 | 0% | 0% |
| BMW | 8 | 7 | 430,881 | 2017-11 | 0% | 0% |
| Bridgecrest | 13 | 12 | 440,523 | 2023-09 | 0% | 0% |
| California Republic | 2 | 2 | 41,580 | 2017-02 | 1% | 1% |
| Capital One | 11 | 11 | 773,108 | 2019-04 | 0% | 29% |
| CarMax | 40 | 39 | 3,232,668 | 2016-12 | 23% | 21% |
| CarMax Select | 6 | 5 | 231,676 | 2024-06 | 34% | 46% |
| Carvana | 23 | 22 | 714,885 | 2020-10 | 35% | 30% |
| Drive | 21 | 21 | 1,568,373 | 2017-05 | 0% | 2% |
| Exeter | 31 | 30 | 1,424,095 | 2020-08 | 0% | 52% |
| Exeter Select | 5 | 4 | 74,899 | 2025-03 | 0% | 57% |
| Fifth Third | 3 | 3 | 209,732 | 2017-07 | 0% | 0% |
| Ford Credit | 29 | 29 | 1,397,825 | 2017-01 | 1% | 1% |
| GM Financial | 36 | 36 | 1,522,851 | 2017-11 | 0% | 0% |
| Honda | 37 | 36 | 3,065,500 | 2017-02 | 6% | 6% |
| Hyundai | 29 | 27 | 1,955,059 | 2017-02 | 30% | 0% |
| Mercedes-Benz | 10 | 10 | 401,465 | 2018-06 | 0% | 0% |
| Nissan | 22 | 22 | 1,353,591 | 2017-02 | 0% | 9% |
| Porsche | 1 | 0 | 7,935 | 2026-08 | 100% | 0% |
| Santander | 42 | 42 | 3,201,394 | 2017-01 | 1% | 2% |
| Toyota | 40 | 39 | 3,203,059 | 2017-01 | 9% | 9% |
| USAA | 2 | 2 | 60,702 | 2017-07 | 0% | 0% |
| Volkswagen | 9 | 9 | 490,247 | 2018-05 | 44% | 8% |
| World Omni | 35 | 34 | 1,503,825 | 2017-02 | 33% | 0% |
| World Omni Select | 7 | 7 | 214,716 | 2019-08 | 16% | 0% |

## How to repeat this

The workflow [`load-cars.yml`](../.github/workflows/load-cars.yml) loads the data. Then:

```bash
uv run python -m pipeline.data_page --data work/cars
```
