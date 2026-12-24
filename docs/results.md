# Results

This page is written by a script. Do not edit it by hand. The command is at the end.

## What was tested

We made 6,013 forecasts for 427 US car loan pools, for months from January 2019 to November 2026. Each forecast used only files that were public on that day. Then we compared it with what the lender reported later.

The error is the sum of all gaps between forecast and result, for each 100 of the real total. A gap counts in full, whether the forecast was too high or too low. Smaller is better. The best method is in bold. [How the simple methods work](models.md#simple-methods).

If a simple method was usually too low or too high in the past, its forecast is corrected by that share. Only results that were known at the time are used. The Rollcast model does not get this correction, because it already learns from the last months of each pool. [Further down](#the-correction) are the numbers the other way around.

## Errors

### Cash collected

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rollcast model | **5.9%** | **5.2%** | **5.1%** | **5.1%** | 15.8 | +1.7% |
| Average moves | 12.2% | 11.8% | 11.6% | 13.0% | 40.1 | -1.3% |
| Last three months | 6.3% | 5.7% | 5.9% | 8.8% | 27.1 | -0.6% |
| Loss curve | 22.8% | 19.9% | 16.7% | 14.2% | 44.0 | +4.9% |

### Defaults

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, loans | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rollcast model | **12.6%** | **12.7%** | **14.2%** | **14.6%** | 216 | +0.9% |
| Average moves | 16.0% | 16.6% | 17.4% | 21.5% | 319 | -0.1% |
| Last three months | 13.9% | 16.7% | 19.2% | 20.6% | 304 | -0.6% |
| Loss curve | 68.8% | 58.9% | 44.7% | 43.7% | 647 | -2.4% |

### Net losses

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rollcast model | **30.5%** | **27.9%** | **29.0%** | **31.4%** | 3.7 | -3.9% |
| Average moves | 34.3% | 33.2% | 33.4% | 41.8% | 4.9 | +7.1% |
| Last three months | 32.9% | 33.2% | 34.1% | 38.3% | 4.5 | +6.3% |
| Loss curve | 82.0% | 85.6% | 76.1% | 71.6% | 8.4 | +9.2% |

## In money

The money that fails and does not come back in the next 12 months is the core of a provision. For each 100 million USD of loans, the forecast from the Rollcast model method was 501,950 USD away from the real loss on average. With the last three months method it was 611,605 USD away. So the first one was 109,655 USD closer to the real loss.

## Does the range hold the result?

Each forecast has a range that should hold the result 80% of the time. The range comes from the size of past errors that were known when the forecast was made. If older ranges held too few results, the new ones are made wider. This is the share of results that really fell inside.

| Forecast | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Cash collected, Rollcast model | 85.5% | 85.0% | 83.7% | 66.0% |
| Defaults, Rollcast model | 83.5% | 87.0% | 85.1% | 83.4% |
| Net losses, Rollcast model | 75.3% | 76.5% | 72.7% | 70.7% |

The same by year in which the forecast was made, 12 months ahead:

| Forecast | 2021 | 2022 | 2023 | 2024 | 2025 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cash collected | 64.7% | 13.2% | 78.7% | 99.4% | 99.4% |
| Defaults | 72.0% | 86.0% | 88.6% | 91.0% | 83.7% |
| Net losses | 54.0% | 65.7% | 95.1% | 91.0% | 81.2% |

A range from past errors cannot know about a kind of year that has never happened. In 2020 and 2021 there were only a few years of filings to learn from, and then came the pandemic, help from the state and high car prices.

## The correction

The errors with and without the correction from past errors, for every method. The numbers that count above are marked with a star.

**Cash collected**

| Method | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Average moves, with\* | 12.2% | 11.8% | 11.6% | 13.0% |
| Average moves, without | 15.2% | 15.1% | 15.3% | 15.4% |
| Last three months, with\* | 6.3% | 5.7% | 5.9% | 8.8% |
| Last three months, without | 7.0% | 7.2% | 8.4% | 10.3% |
| Loss curve, with\* | 22.8% | 19.9% | 16.7% | 14.2% |
| Loss curve, without | 22.3% | 18.9% | 15.6% | 12.5% |
| Rollcast model, with | 6.2% | 5.7% | 5.8% | 5.9% |
| Rollcast model, without\* | 5.9% | 5.2% | 5.1% | 5.1% |

**Defaults**

| Method | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Average moves, with\* | 16.0% | 16.6% | 17.4% | 21.5% |
| Average moves, without | 23.7% | 23.3% | 21.3% | 19.7% |
| Last three months, with\* | 13.9% | 16.7% | 19.2% | 20.6% |
| Last three months, without | 15.5% | 18.9% | 22.7% | 22.4% |
| Loss curve, with\* | 68.8% | 58.9% | 44.7% | 43.7% |
| Loss curve, without | 68.1% | 57.7% | 42.9% | 39.7% |
| Rollcast model, with | 12.7% | 12.8% | 14.4% | 16.8% |
| Rollcast model, without\* | 12.6% | 12.7% | 14.2% | 14.6% |

**Net losses**

| Method | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Average moves, with\* | 34.3% | 33.2% | 33.4% | 41.8% |
| Average moves, without | 45.1% | 46.2% | 46.7% | 47.4% |
| Last three months, with\* | 32.9% | 33.2% | 34.1% | 38.3% |
| Last three months, without | 37.6% | 39.7% | 45.0% | 45.3% |
| Loss curve, with\* | 82.0% | 85.6% | 76.1% | 71.6% |
| Loss curve, without | 82.4% | 87.7% | 76.2% | 70.9% |
| Rollcast model, with | 30.9% | 28.3% | 31.5% | 36.9% |
| Rollcast model, without\* | 30.5% | 27.9% | 29.0% | 31.4% |

## By year

Six months ahead. The year is the one in which the forecast was made.

| Year | Pools | Cash collected, Rollcast model | Cash collected, last three months | Defaults, Rollcast model | Defaults, last three months | Net losses, Rollcast model | Net losses, last three months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2019 | 70 | **3.7%** | 8.2% | **11.3%** | 24.9% | **28.7%** | 29.0% |
| 2020 | 117 | 5.3% | **4.5%** | 30.7% | **27.0%** | 55.9% | **31.3%** |
| 2021 | 159 | **6.1%** | 6.2% | **14.4%** | 21.6% | **44.3%** | 53.5% |
| 2022 | 195 | **7.4%** | 10.6% | **14.0%** | 18.4% | **26.6%** | 33.4% |
| 2023 | 176 | 5.1% | **4.7%** | **11.3%** | 18.3% | **21.4%** | 38.5% |
| 2024 | 156 | 4.0% | **3.4%** | **10.9%** | 14.2% | **24.7%** | 29.6% |
| 2025 | 197 | **3.4%** | 4.1% | **11.2%** | 15.0% | **19.4%** | 28.7% |
| 2026 | 78 | **3.5%** | 4.4% | **14.2%** | 21.2% | **27.7%** | 37.0% |

## By lender

Six months ahead.

| Lender | Pools | Cash collected, Rollcast model | Cash collected, last three months | Defaults, Rollcast model | Defaults, last three months | Net losses, Rollcast model | Net losses, last three months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ally | 11 | **3.3%** | 4.9% | 22.3% | **17.2%** | 32.9% | **26.1%** |
| AmeriCredit | 17 | **6.3%** | 7.0% | **10.5%** | 16.6% | **27.8%** | 30.1% |
| BMW | 6 | 3.4% | **2.7%** | **67.2%** | 67.7% | 50.4% | **37.3%** |
| Bridgecrest | 10 | 7.5% | **4.6%** | 22.4% | **21.9%** | **20.6%** | 29.5% |
| California Republic | 1 | **3.3%** | 5.9% | 21.1% | **16.4%** | 37.1% | **20.7%** |
| Capital One | 10 | **3.6%** | 4.0% | 35.6% | **22.2%** | 86.3% | **60.4%** |
| CarMax | 32 | **3.9%** | 5.6% | **13.5%** | 17.1% | **28.0%** | 33.2% |
| CarMax Select | 3 | 2.7% | **2.2%** | **13.9%** | 17.1% |  |  |
| Carvana | 19 | **8.6%** | 8.7% | **12.8%** | 14.3% | 27.5% | **26.2%** |
| Drive | 18 | **7.3%** | 9.2% | **15.7%** | 22.2% | **30.7%** | 32.6% |
| Exeter | 24 | 7.9% | **7.8%** | **10.0%** | 16.5% | **21.9%** | 36.2% |
| Exeter Select | 1 | 6.0% | **4.6%** | 33.5% | **31.3%** |  |  |
| Fifth Third | 2 | **3.0%** | 3.2% | 26.1% | **19.4%** | 65.8% | **57.7%** |
| Ford Credit | 23 | 3.7% | **3.6%** | 28.7% | **24.7%** | 41.2% | **39.8%** |
| GM Financial | 29 | **4.4%** | 5.1% | 18.8% | **16.4%** | 40.1% | **36.7%** |
| Honda | 26 | **4.4%** | 4.8% | **17.9%** | 31.2% | **41.4%** | 49.1% |
| Hyundai | 21 | **4.1%** | 5.7% | 21.8% | **21.0%** | 49.4% | **40.5%** |
| Mercedes-Benz | 9 | **5.5%** | 6.8% | 19.0% | **18.2%** | **30.2%** | 30.6% |
| Nissan | 17 | **3.7%** | 5.0% | **19.5%** | 19.7% | 58.1% | **56.3%** |
| Santander | 37 | **6.5%** | 8.4% | **12.3%** | 19.0% | **26.6%** | 33.7% |
| Toyota | 29 | **4.1%** | 4.6% | **18.3%** | 19.9% | **60.1%** | 63.1% |
| USAA | 1 | 6.2% | **3.4%** | **38.9%** | 1331.2% | **96.5%** | 100.1% |
| Volkswagen | 9 | **5.1%** | 6.0% | 32.7% | **20.5%** | 78.7% | **61.0%** |
| World Omni | 22 | **6.2%** | 6.9% | 33.1% | **32.0%** | 147.7% | **138.7%** |
| World Omni Select | 5 | **9.8%** | 10.3% | **22.3%** | 23.3% | 66.9% | **63.6%** |

## By credit score

Six months ahead. A pool is placed by the credit score of its middle loan at the start.

| Middle score | Pools | Cash collected, Rollcast model | Cash collected, last three months | Defaults, Rollcast model | Defaults, last three months | Net losses, Rollcast model | Net losses, last three months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Below 620 | 113 | **6.9%** | 8.1% | **13.1%** | 19.0% | **26.6%** | 32.7% |
| 620 to 679 | 6 | **9.8%** | 10.2% | **22.5%** | 23.5% | 66.9% | **63.6%** |
| 680 to 739 | 52 | **4.6%** | 6.1% | **14.2%** | 16.7% | **28.5%** | 31.9% |
| 740 and more | 211 | **4.3%** | 4.9% | **23.1%** | 23.4% | 52.0% | **48.5%** |

## Where the model does worse

Every year, lender and credit score group in which the simple method had a smaller error, six months ahead. Groups with few pools can differ by luck.

| Group | Number | Pools | Rollcast model | Last three months |
| --- | ---: | ---: | ---: | ---: |
| Year 2020 | Cash collected | 117 | 5.3% | 4.5% |
| Year 2020 | Defaults | 117 | 30.7% | 27.0% |
| Year 2020 | Net losses | 116 | 55.9% | 31.3% |
| Year 2023 | Cash collected | 176 | 5.1% | 4.7% |
| Year 2024 | Cash collected | 156 | 4.0% | 3.4% |
| Ally | Defaults | 11 | 22.3% | 17.2% |
| Ally | Net losses | 7 | 32.9% | 26.1% |
| BMW | Cash collected | 6 | 3.4% | 2.7% |
| BMW | Net losses | 6 | 50.4% | 37.3% |
| Bridgecrest | Cash collected | 10 | 7.5% | 4.6% |
| Bridgecrest | Defaults | 10 | 22.4% | 21.9% |
| California Republic | Defaults | 1 | 21.1% | 16.4% |
| California Republic | Net losses | 1 | 37.1% | 20.7% |
| Capital One | Defaults | 10 | 35.6% | 22.2% |
| Capital One | Net losses | 9 | 86.3% | 60.4% |
| CarMax Select | Cash collected | 3 | 2.7% | 2.2% |
| Carvana | Net losses | 14 | 27.5% | 26.2% |
| Exeter | Cash collected | 24 | 7.9% | 7.8% |
| Exeter Select | Cash collected | 1 | 6.0% | 4.6% |
| Exeter Select | Defaults | 1 | 33.5% | 31.3% |
| Fifth Third | Defaults | 2 | 26.1% | 19.4% |
| Fifth Third | Net losses | 2 | 65.8% | 57.7% |
| Ford Credit | Cash collected | 23 | 3.7% | 3.6% |
| Ford Credit | Defaults | 23 | 28.7% | 24.7% |
| Ford Credit | Net losses | 23 | 41.2% | 39.8% |
| GM Financial | Defaults | 29 | 18.8% | 16.4% |
| GM Financial | Net losses | 29 | 40.1% | 36.7% |
| Hyundai | Defaults | 21 | 21.8% | 21.0% |
| Hyundai | Net losses | 21 | 49.4% | 40.5% |
| Mercedes-Benz | Defaults | 9 | 19.0% | 18.2% |
| Nissan | Net losses | 17 | 58.1% | 56.3% |
| USAA | Cash collected | 1 | 6.2% | 3.4% |
| Volkswagen | Defaults | 9 | 32.7% | 20.5% |
| Volkswagen | Net losses | 9 | 78.7% | 61.0% |
| World Omni | Defaults | 22 | 33.1% | 32.0% |
| World Omni | Net losses | 22 | 147.7% | 138.7% |
| World Omni Select | Net losses | 5 | 66.9% | 63.6% |
| Credit score 620 to 679 | Net losses | 5 | 66.9% | 63.6% |
| Credit score 740 and more | Net losses | 198 | 52.0% | 48.5% |

## Other kinds of models

Our model is split into a loan part and a time part, so that it can run in a browser and give reasons. This table compares it with others on single moves of loans, in years the models never saw. The number is the log loss, a measure of how far the chances were from what happened. Smaller is better.

| Year | Same chance for all | Our model | Without the split | Neural network |
| --- | ---: | ---: | ---: | ---: |
| 2019 | 0.2202 | 0.1847 | 0.1832 | 0.1885 |
| 2020 | 0.2055 | 0.1743 | 0.1729 | 0.1753 |
| 2021 | 0.2323 | 0.1988 | 0.1971 | 0.1981 |
| 2022 | 0.2440 | 0.2052 | 0.2035 | 0.2034 |
| 2023 | 0.2526 | 0.2098 | 0.2080 | 0.2078 |
| 2024 | 0.2502 | 0.2086 | 0.2066 | 0.2051 |
| 2025 | 0.2706 | 0.2257 | 0.2236 | 0.2215 |
| 2026 | 0.2723 | 0.2245 | 0.2222 | 0.2191 |

On average, the model without the split is 0.9% better than ours. The neural network, which reads the last 12 months of each loan, is 0.7% better. We [do not use it](decisions/0019-no-neural-network.md).

## Is it equally right for each group of borrowers?

Expected defaults in the next month for each real one, in years the model never saw. Above 1 means that the model expected too many. A group should be close to the line for all loans. If not, its borrowers look riskier, or safer, than they are. This is before the model corrects itself with the last months of each pool.

| Group | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All loans | 0.98 | 1.10 | 1.13 | 1.22 | 1.15 | 1.09 | 1.07 | 1.00 |
| Credit score below 600 | 0.97 | 1.10 | 1.14 | 1.24 | 1.17 | 1.10 | 1.13 | 1.06 |
| Credit score 600 to 659 | 0.97 | 1.07 | 1.10 | 1.18 | 1.12 | 1.06 | 1.06 | 0.97 |
| Credit score 660 to 719 | 0.97 | 1.13 | 1.11 | 1.18 | 1.09 | 1.11 | 0.96 | 0.90 |
| Credit score 720 or more | 1.07 | 1.20 | 1.24 | 1.30 | 1.14 | 1.19 | 0.93 | 0.95 |
| Loan up to 90% of the car's value | 1.00 | 1.17 | 1.16 | 1.25 | 1.22 | 1.22 | 1.21 | 1.14 |
| Loan over 90% to 110% of the car's value | 0.97 | 1.12 | 1.16 | 1.23 | 1.18 | 1.14 | 1.12 | 1.03 |
| Loan over 110% of the car's value | 0.98 | 1.08 | 1.11 | 1.20 | 1.11 | 1.05 | 1.05 | 0.98 |

## The lender tool on small books

Most lenders have far fewer loans than these pools. So we took random samples of loans, gave the lender tool only their last months as a loan file, and compared its forecast with what those loans did in the next 12 months. The built-in model came from the time before. New loans are not part of this test.

The error for 12 months in total. "Without" means only the moves in the file. "Same as before" keeps the last three months: the same share of the balance is paid or lost, and the balance shrinks as fast as it did. A file with three months has only two of these.

| Loans | Months in the file | Books | Cash, with model | Cash, without | Cash, same as before | Defaults, with model | Defaults, without | Defaults, same as before | Net losses, with model | Net losses, without | Net losses, same as before |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 3 | 628 | **6.6%** | 6.9% | 11.1% | **35.9%** | 37.3% | 36.6% | **39.2%** | 56.0% | 49.1% |
| 500 | 6 | 628 | **6.0%** | 6.6% | 10.8% | 32.9% | **31.8%** | 33.1% | **38.1%** | 43.2% | 41.1% |
| 500 | 12 | 628 | **5.9%** | 6.7% | 10.6% | 27.5% | **26.8%** | 36.8% | 39.8% | **37.1%** | 53.7% |
| 5,000 | 3 | 628 | **4.5%** | 4.9% | 9.4% | 25.8% | 25.8% | **17.9%** | 30.7% | 40.9% | **29.6%** |
| 5,000 | 6 | 628 | **4.5%** | 5.3% | 9.4% | 22.8% | 21.5% | **17.3%** | 28.6% | 28.7% | **25.2%** |
| 5,000 | 12 | 628 | **4.8%** | 5.7% | 9.2% | 18.6% | **17.9%** | 18.5% | 29.5% | **24.8%** | 28.4% |
| 50,000 | 3 | 94 | **3.5%** | 5.5% | 8.4% | 15.3% | 16.3% | **14.1%** | **24.7%** | 42.5% | 34.9% |
| 50,000 | 6 | 123 | **4.1%** | 6.1% | 9.1% | 18.4% | 17.9% | **15.5%** | 23.8% | 25.8% | **20.5%** |
| 50,000 | 12 | 155 | **4.3%** | 6.1% | 8.9% | 16.8% | **15.8%** | 16.3% | 28.8% | 28.4% | **25.3%** |

The share of single months in which the result was inside the range, which should be 80%.

| Loans | Months in the file | Cash | Defaults | Net losses |
| --- | ---: | ---: | ---: | ---: |
| 500 | 3 | 82.9% | 90.7% | 91.4% |
| 500 | 6 | 88.1% | 93.3% | 93.1% |
| 500 | 12 | 88.2% | 93.0% | 92.1% |
| 5,000 | 3 | 80.3% | 78.3% | 86.5% |
| 5,000 | 6 | 82.7% | 83.4% | 87.9% |
| 5,000 | 12 | 83.8% | 86.3% | 87.6% |
| 50,000 | 3 | 82.1% | 75.7% | 75.6% |
| 50,000 | 6 | 82.6% | 81.6% | 80.7% |
| 50,000 | 12 | 83.6% | 83.2% | 81.7% |

A part of each range is the usual error of such forecasts, as a share of the forecast. This is the share that would make the ranges of the largest books hold exactly 80%. The share that the tool uses is in brackets.

| Month | Cash | Defaults | Net losses |
| --- | ---: | ---: | ---: |
| 1 | 6.1% (6.5%) | 10.3% (15.0%) | 16.7% (15.0%) |
| 2 to 3 | 6.1% (7.5%) | 18.0% (23.0%) | 18.2% (21.0%) |
| 4 to 5 | 8.0% (8.5%) | 31.0% (31.0%) | 27.9% (27.0%) |
| 6 to 12 | 8.1% (9.0%) | 33.4% (35.0%) | 29.9% (30.0%) |

The built-in model counts as much as a fixed number of the user's own loans in each group. The tool uses 40. This is the average error for other numbers.

| Counts as | 500 loans | 5,000 loans | 50,000 loans |
| --- | ---: | ---: | ---: |
| 10 | 26.5% | 18.7% | 15.4% |
| 40 | 25.8% | 18.9% | 15.5% |
| 160 | 25.1% | 19.2% | 15.7% |
| 640 | 23.8% | 19.6% | 16.1% |

## Speed and machine time

A file with 100,000 loans and 6 months (600,000 rows) takes 2 seconds to read and 21 seconds from the check to the full result, with three scenarios, the provision and the test on the past. This was measured in a real browser on a machine with 4 processor threads. Our target is less than 30 seconds in total. The command is `node tools/measure-speed.ts` in the folder `web`.

All heavy work runs on the free machines that GitHub gives to public repos. These are the machine minutes of the newest good run of each workflow, all jobs added up. Counted by `tools/count_minutes.py`.

| Workflow | Day | Jobs | Minutes |
| --- | ---: | ---: | ---: |
| Load car loans | 2026-12-23 | 22 | 106 |
| Train and test the models | 2026-12-23 | 60 | 460 |
| Checks | 2026-12-23 | 8 | 7 |

## How to repeat this

The data and the tests are files in the [releases](https://github.com/MelvTheGoat/Rollcast/releases) of this repo. The tests run in the workflow [`learn.yml`](../.github/workflows/learn.yml).

```bash
uv run python -m pipeline.results --data work/cars --tests work/model/tests.parquet \
  --scores work/model/payments.parquet --models work/model
```
