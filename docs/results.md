# Results

This page is written by a script. Do not edit it by hand. The command is at the end.

## What was tested

We made 6,014 forecasts for 427 US car loan pools, for months from January 2019 to November 2026. Each forecast used only files that were public on that day. Then we compared it with what the lender reported later.

The error is the sum of all gaps between forecast and result, for each 100 of the real total. A gap counts in full, whether the forecast was too high or too low. Smaller is better. The best method is in bold. [How the simple methods work](models.md#simple-methods).

If a simple method was usually too low or too high in the past, its forecast is corrected by that share. Only results that were known at the time are used. The Rollcast model does not get this correction, because it already learns from the last months of each pool. [Further down](#the-correction) are the numbers the other way around.

## Errors

### Cash collected

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rollcast model | **6.5%** | **5.9%** | **5.7%** | **5.6%** | 17.3 | +0.8% |
| Average moves | 12.7% | 12.6% | 12.5% | 13.6% | 42.4 | -1.4% |
| Last three months | 6.7% | 6.3% | 6.5% | 9.3% | 28.7 | -1.0% |
| Loss curve | 24.5% | 21.6% | 18.4% | 15.9% | 49.4 | +5.4% |

### Defaults

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, loans | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rollcast model | **12.6%** | **12.7%** | **14.1%** | **14.8%** | 218 | +0.5% |
| Average moves | 16.0% | 16.6% | 17.4% | 21.5% | 319 | -0.1% |
| Last three months | 13.9% | 16.7% | 19.2% | 20.6% | 304 | -0.6% |
| Loss curve | 68.8% | 58.9% | 44.7% | 43.7% | 646 | -2.4% |

### Net losses

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rollcast model | 33.0% | **29.9%** | **29.6%** | **29.7%** | 3.5 | +11.4% |
| Average moves | 34.3% | 33.3% | 33.4% | 41.8% | 4.9 | +7.1% |
| Last three months | **32.9%** | 33.2% | 34.2% | 38.3% | 4.5 | +6.3% |
| Loss curve | 82.0% | 85.6% | 76.1% | 71.6% | 8.4 | +9.1% |

## In money

The money that fails and does not come back in the next 12 months is the core of a provision. For each 100 million USD of loans, the forecast from the Rollcast model method was 474,227 USD away from the real loss on average. With the last three months method it was 610,737 USD away. So the first one was 136,510 USD closer to the real loss.

## Does the range hold the result?

Each forecast has a range that should hold the result 80% of the time. The range comes from the size of past errors that were known when the forecast was made. If older ranges held too few results, the new ones are made wider. This is the share of results that really fell inside.

| Forecast | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Cash collected, Rollcast model | 86.3% | 86.9% | 84.6% | 66.8% |
| Defaults, Rollcast model | 83.5% | 87.0% | 86.8% | 83.8% |
| Net losses, Rollcast model | 80.6% | 81.2% | 79.1% | 68.5% |

The same by year in which the forecast was made, 12 months ahead:

| Forecast | 2021 | 2022 | 2023 | 2024 | 2025 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cash collected | 60.8% | 17.9% | 84.4% | 98.3% | 99.2% |
| Defaults | 73.0% | 84.9% | 88.6% | 92.7% | 83.9% |
| Net losses | 45.2% | 66.9% | 81.4% | 97.3% | 96.2% |

A range from past errors cannot know about a kind of year that has never happened. In 2020 and 2021 there were only a few years of filings to learn from, and then came the pandemic, help from the state and high car prices.

## The correction

The errors with and without the correction from past errors, for every method. The numbers that count above are marked with a star.

**Cash collected**

| Method | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Average moves, with\* | 12.7% | 12.6% | 12.5% | 13.6% |
| Average moves, without | 15.5% | 15.6% | 15.9% | 15.9% |
| Last three months, with\* | 6.7% | 6.3% | 6.5% | 9.3% |
| Last three months, without | 7.4% | 7.7% | 9.0% | 10.8% |
| Loss curve, with\* | 24.5% | 21.6% | 18.4% | 15.9% |
| Loss curve, without | 24.0% | 20.8% | 17.4% | 14.3% |
| Rollcast model, with | 6.7% | 6.3% | 6.5% | 6.4% |
| Rollcast model, without\* | 6.5% | 5.9% | 5.7% | 5.6% |

**Defaults**

| Method | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Average moves, with\* | 16.0% | 16.6% | 17.4% | 21.5% |
| Average moves, without | 23.7% | 23.3% | 21.3% | 19.7% |
| Last three months, with\* | 13.9% | 16.7% | 19.2% | 20.6% |
| Last three months, without | 15.5% | 18.9% | 22.7% | 22.4% |
| Loss curve, with\* | 68.8% | 58.9% | 44.7% | 43.7% |
| Loss curve, without | 68.1% | 57.8% | 43.0% | 39.7% |
| Rollcast model, with | 12.7% | 12.8% | 14.4% | 16.9% |
| Rollcast model, without\* | 12.6% | 12.7% | 14.1% | 14.8% |

**Net losses**

| Method | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Average moves, with\* | 34.3% | 33.3% | 33.4% | 41.8% |
| Average moves, without | 45.2% | 46.3% | 46.7% | 47.4% |
| Last three months, with\* | 32.9% | 33.2% | 34.2% | 38.3% |
| Last three months, without | 37.6% | 39.7% | 45.0% | 45.3% |
| Loss curve, with\* | 82.0% | 85.6% | 76.1% | 71.6% |
| Loss curve, without | 82.4% | 87.7% | 76.2% | 70.9% |
| Rollcast model, with | 32.0% | 29.3% | 31.0% | 34.8% |
| Rollcast model, without\* | 33.0% | 29.9% | 29.6% | 29.7% |

## By year

Six months ahead. The year is the one in which the forecast was made.

| Year | Pools | Cash collected, Rollcast model | Cash collected, last three months | Defaults, Rollcast model | Defaults, last three months | Net losses, Rollcast model | Net losses, last three months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2019 | 70 | **3.7%** | 8.2% | **11.3%** | 24.9% | **19.8%** | 29.0% |
| 2020 | 117 | 6.8% | **5.6%** | 30.5% | **27.0%** | 56.2% | **31.4%** |
| 2021 | 159 | 6.7% | **6.2%** | **14.8%** | 21.6% | 58.1% | **53.5%** |
| 2022 | 195 | **6.7%** | 10.9% | **13.9%** | 18.4% | **28.1%** | 33.4% |
| 2023 | 177 | **7.2%** | 7.2% | **11.4%** | 18.3% | **22.9%** | 38.6% |
| 2024 | 156 | 5.7% | **4.2%** | **10.8%** | 14.2% | **25.2%** | 29.6% |
| 2025 | 197 | **3.7%** | 4.1% | **11.2%** | 15.0% | **20.2%** | 28.7% |
| 2026 | 78 | **3.7%** | 4.4% | **13.5%** | 21.2% | **27.7%** | 37.0% |

## By lender

Six months ahead.

| Lender | Pools | Cash collected, Rollcast model | Cash collected, last three months | Defaults, Rollcast model | Defaults, last three months | Net losses, Rollcast model | Net losses, last three months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ally | 11 | **3.4%** | 4.9% | 22.2% | **17.2%** | 31.3% | **26.1%** |
| AmeriCredit | 17 | **6.3%** | 7.0% | **10.6%** | 16.6% | 50.3% | **30.1%** |
| BMW | 6 | 25.9% | **19.8%** | **57.1%** | 64.6% | 59.8% | **44.4%** |
| Bridgecrest | 10 | 7.4% | **4.6%** | **21.7%** | 21.9% | **22.6%** | 29.5% |
| California Republic | 1 | **3.3%** | 5.9% | 21.0% | **16.4%** | 27.4% | **20.8%** |
| Capital One | 10 | 13.7% | **12.8%** | 33.6% | **22.9%** | 80.7% | **61.2%** |
| CarMax | 32 | **3.8%** | 5.6% | **13.4%** | 17.1% | **23.9%** | 33.2% |
| CarMax Select | 3 | 2.7% | **2.2%** | **14.0%** | 17.1% |  |  |
| Carvana | 19 | **8.1%** | 8.7% | **12.6%** | 14.3% | 26.3% | **26.2%** |
| Drive | 18 | **7.3%** | 9.2% | **15.9%** | 22.2% | **26.8%** | 32.6% |
| Exeter | 24 | **7.5%** | 7.8% | **9.9%** | 16.5% | **21.7%** | 36.2% |
| Exeter Select | 1 | 6.8% | **4.6%** | 32.3% | **31.3%** |  |  |
| Fifth Third | 2 | 3.3% | **3.2%** | 26.3% | **19.4%** | **49.6%** | 57.7% |
| Ford Credit | 23 | 3.9% | **3.6%** | 28.5% | **24.7%** | 41.6% | **39.8%** |
| GM Financial | 29 | **4.5%** | 5.1% | 18.7% | **16.4%** | 49.1% | **36.7%** |
| Honda | 26 | **4.2%** | 4.8% | **17.7%** | 31.3% | **36.9%** | 49.1% |
| Hyundai | 21 | **4.3%** | 5.7% | 21.6% | **21.0%** | 42.0% | **40.5%** |
| Mercedes-Benz | 9 | **5.5%** | 6.8% | 19.1% | **18.2%** | 49.1% | **30.6%** |
| Nissan | 17 | **3.8%** | 4.9% | **19.3%** | 19.7% | **53.6%** | 56.6% |
| Santander | 37 | **6.5%** | 8.4% | **12.5%** | 19.0% | **23.9%** | 33.7% |
| Toyota | 29 | **3.8%** | 4.6% | **18.2%** | 19.9% | **52.3%** | 63.2% |
| USAA | 1 | 6.4% | **3.4%** | **38.8%** | 1331.2% | **85.2%** | 100.1% |
| Volkswagen | 9 | **5.3%** | 6.1% | 31.8% | **20.6%** | 70.1% | **61.0%** |
| World Omni | 22 | **6.2%** | 6.9% | 32.9% | **32.1%** | 171.3% | **138.8%** |
| World Omni Select | 5 | **10.2%** | 10.3% | **21.6%** | 23.3% | 69.0% | **63.6%** |

## By credit score

Six months ahead. A pool is placed by the credit score of its middle loan at the start.

| Middle score | Pools | Cash collected, Rollcast model | Cash collected, last three months | Defaults, Rollcast model | Defaults, last three months | Net losses, Rollcast model | Net losses, last three months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Below 620 | 113 | **6.8%** | 8.1% | **13.1%** | 19.0% | **27.3%** | 32.7% |
| 620 to 679 | 6 | **10.2%** | 10.3% | **21.9%** | 23.5% | 69.0% | **63.6%** |
| 680 to 739 | 52 | **4.4%** | 6.1% | **14.1%** | 16.7% | **24.7%** | 31.9% |
| 740 and more | 211 | **5.5%** | 5.9% | **22.8%** | 23.4% | 54.3% | **48.7%** |

## What the split design costs

The model is split into a loan part and a time part, so that it can run in a browser. This table compares single moves of loans in years the model never saw. The number is the log loss, a measure of how far the chances were from what happened. Smaller is better.

| Year | Same chance for all | Split model | Without the split |
| --- | ---: | ---: | ---: |
| 2019 | 0.2202 | 0.1847 | 0.1832 |
| 2020 | 0.2080 | 0.1771 | 0.1757 |
| 2021 | 0.2322 | 0.1988 | 0.1971 |
| 2022 | 0.2440 | 0.2053 | 0.2035 |
| 2023 | 0.2606 | 0.2180 | 0.2162 |
| 2024 | 0.2498 | 0.2082 | 0.2062 |
| 2025 | 0.2708 | 0.2259 | 0.2238 |
| 2026 | 0.2720 | 0.2243 | 0.2220 |

On average, the split makes the score 0.9% worse.

## How to repeat this

The data and the tests are files in the [releases](https://github.com/MelvTheGoat/Rollcast/releases) of this repo. The tests run in the workflow [`learn.yml`](../.github/workflows/learn.yml).

```bash
uv run python -m pipeline.results --data work/cars --tests work/learn/tests.parquet
```
