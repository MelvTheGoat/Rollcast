# Results

This page is written by a script. Do not edit it by hand. The command is at the end.

## What was tested

We made 12,139 forecasts for 429 US car loan pools, for months from June 2018 to November 2026. Each forecast used only files that were public on that day. Then we compared it with what the lender reported later.

The error is the sum of all gaps between forecast and result, for each 100 of the real total. A gap counts in full, whether the forecast was too high or too low. Smaller is better. The best method is in bold. [How the simple methods work](models.md#simple-methods).

If a method was usually too low or too high in the past, its forecast is corrected by that share. Only results that were known at the time are used, and every method gets this correction. The numbers without it are further down.

## Errors

### Cash collected

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Average moves | 13.2% | 12.6% | 12.7% | 12.3% | 38.3 | -0.4% |
| Last three months | **7.6%** | **6.9%** | **7.2%** | **8.5%** | 26.3 | -0.1% |
| Loss curve | 25.0% | 21.7% | 18.4% | 15.9% | 49.5 | +5.0% |

### Defaults

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, loans | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Average moves | 15.8% | **16.7%** | **17.4%** | 21.7% | 322 | +0.2% |
| Last three months | **14.6%** | 16.7% | 19.4% | **20.7%** | 308 | -0.2% |
| Loss curve | 71.9% | 58.3% | 45.7% | 41.8% | 622 | -5.4% |

### Net losses

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Average moves | 32.8% | 34.7% | **33.4%** | 39.1% | 4.6 | +6.5% |
| Last three months | **32.0%** | **33.6%** | 34.2% | **35.3%** | 4.2 | +4.2% |
| Loss curve | 87.0% | 84.4% | 77.0% | 65.3% | 7.7 | +2.3% |

## In money

The money that fails and does not come back in the next 12 months is the core of a provision. For each 100 million USD of loans, the forecast from the last three months method was 563,333 USD away from the real loss on average. With the average moves method it was 625,112 USD away. So the first one was 61,779 USD closer to the real loss.

## Does the range hold the result?

Each forecast has a range that should hold the result 80% of the time. The range comes from the size of past errors that were known when the forecast was made. If older ranges held too few results, the new ones are made wider. This is the share of results that really fell inside.

| Forecast | 1 month | 3 months | 6 months | 12 months |
| --- | ---: | ---: | ---: | ---: |
| Cash collected, last three months | 85.3% | 84.4% | 84.7% | 79.2% |
| Defaults, last three months | 83.7% | 87.7% | 86.2% | 81.8% |
| Net losses, last three months | 77.5% | 81.4% | 74.0% | 67.7% |

The same by year in which the forecast was made, 12 months ahead:

| Forecast | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cash collected | 54.5% | 71.9% | 72.4% | 92.5% | 95.6% | 99.2% |
| Defaults | 56.7% | 63.4% | 95.4% | 94.7% | 93.3% | 94.4% |
| Net losses | 30.8% | 41.6% | 89.9% | 97.1% | 92.7% | 98.2% |

A range from past errors cannot know about a kind of year that has never happened. In 2020 and 2021 there were only a few years of filings to learn from, and then came the pandemic, help from the state and high car prices.

## Without the correction

The same errors, if past errors are not used to correct the forecasts.

**Cash collected**

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Average moves | 15.9% | 15.8% | 16.0% | 16.0% | 49.8 | -14.7% |
| Last three months | **8.4%** | **8.6%** | **9.7%** | **11.3%** | 35.3 | -10.2% |
| Loss curve | 24.5% | 20.8% | 17.5% | 14.3% | 44.5 | +4.1% |

**Defaults**

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, loans | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Average moves | 24.2% | 23.7% | **21.5%** | **20.0%** | 297 | +8.7% |
| Last three months | **16.2%** | **19.4%** | 22.9% | 22.6% | 336 | +8.4% |
| Loss curve | 70.2% | 56.7% | 43.9% | 40.6% | 603 | +9.9% |

**Net losses**

| Method | 1 month | 3 months | 6 months | 12 months | Average error of a forecast at 12 months, USD million | Too high or low at 12 months |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Average moves | 44.2% | 45.8% | 46.4% | 46.9% | 5.6 | +33.4% |
| Last three months | **36.7%** | **39.5%** | **44.6%** | **45.2%** | 5.4 | +32.4% |
| Loss curve | 86.5% | 85.2% | 76.6% | 72.0% | 8.5 | +34.7% |

## By year

Six months ahead. The year is the one in which the forecast was made.

| Year | Pools | Cash collected, last three months | Cash collected, average moves | Defaults, last three months | Defaults, average moves | Net losses, last three months | Net losses, average moves |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | 27 | **7.9%** | 9.1% | 40.2% | **37.3%** | 31.2% | **30.9%** |
| 2019 | 75 | **8.6%** | 13.0% | 23.4% | **23.0%** | **29.5%** | 32.7% |
| 2020 | 119 | **5.8%** | 11.0% | 25.8% | **21.7%** | **32.7%** | 36.3% |
| 2021 | 164 | **6.0%** | 12.3% | 21.6% | **20.5%** | 54.7% | **53.0%** |
| 2022 | 198 | **10.9%** | 14.8% | 16.7% | **16.2%** | 32.0% | **31.6%** |
| 2023 | 181 | **7.7%** | 18.0% | 18.9% | **16.4%** | 39.1% | **35.7%** |
| 2024 | 190 | **9.2%** | 13.7% | 18.6% | **14.5%** | 35.3% | **30.9%** |
| 2025 | 199 | **3.9%** | 9.7% | 14.0% | **13.9%** | 27.4% | **26.5%** |
| 2026 | 80 | **4.8%** | 7.9% | 21.2% | **14.6%** | 36.0% | **31.7%** |

## By lender

Six months ahead.

| Lender | Pools | Cash collected, last three months | Cash collected, average moves | Defaults, last three months | Defaults, average moves | Net losses, last three months | Net losses, average moves |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ally | 11 | **5.2%** | 9.1% | **19.6%** | 30.6% | **26.3%** | 41.0% |
| AmeriCredit | 17 | **7.0%** | 12.0% | **17.5%** | 18.1% | **30.6%** | 35.7% |
| BMW | 6 | **25.1%** | 40.7% | **63.3%** | 84.4% | 60.4% | **59.4%** |
| Bridgecrest | 10 | **4.2%** | 11.3% | 20.8% | **15.3%** | 28.2% | **23.4%** |
| California Republic | 1 | **5.8%** | 13.5% | **19.5%** | 27.6% | **24.1%** | 34.4% |
| Capital One | 10 | **16.1%** | 22.6% | **24.9%** | 29.2% | **59.3%** | 61.9% |
| CarMax | 32 | **5.4%** | 11.5% | 17.8% | **15.6%** | 32.8% | **30.5%** |
| CarMax Select | 3 | **1.8%** | 5.8% | 15.4% | **15.0%** |  |  |
| Carvana | 20 | **8.7%** | 17.2% | 14.2% | **11.2%** | **26.3%** | 31.6% |
| Drive | 18 | **9.1%** | 11.3% | 22.3% | **19.5%** | **32.4%** | 33.4% |
| Exeter | 24 | **7.8%** | 15.0% | 16.1% | **13.5%** | 36.1% | **32.6%** |
| Exeter Select | 1 | 6.1% | **0.8%** | 30.3% | **23.7%** |  |  |
| Fifth Third | 2 | **5.6%** | 10.6% | 26.1% | **20.8%** | 63.9% | **56.9%** |
| Ford Credit | 23 | **3.6%** | 8.7% | **25.4%** | 40.5% | **40.6%** | 51.0% |
| GM Financial | 30 | **5.0%** | 10.1% | **16.5%** | 19.6% | **37.1%** | 38.6% |
| Honda | 27 | **6.5%** | 13.2% | 32.1% | **31.8%** | **49.2%** | 51.0% |
| Hyundai | 21 | **7.4%** | 11.2% | **22.4%** | 29.6% | **39.9%** | 41.3% |
| Mercedes-Benz | 9 | **8.0%** | 12.0% | **21.2%** | 28.8% | **32.5%** | 32.7% |
| Nissan | 17 | **5.6%** | 14.0% | **19.3%** | 31.7% | **56.4%** | 58.5% |
| Santander | 38 | **9.6%** | 11.6% | 19.5% | **15.0%** | 33.8% | **30.5%** |
| Toyota | 29 | **4.4%** | 13.3% | **20.4%** | 22.3% | **65.1%** | 67.9% |
| USAA | 1 | **3.3%** | 7.9% | **323.5%** | 387.2% | **319.9%** | 396.5% |
| Volkswagen | 9 | **7.3%** | 11.5% | **25.1%** | 26.0% | 65.6% | **56.9%** |
| World Omni | 22 | **8.4%** | 12.2% | **32.9%** | 37.0% | 152.6% | **150.3%** |
| World Omni Select | 5 | 11.4% | **11.3%** | **26.4%** | 35.1% | 66.3% | **60.9%** |

## How to repeat this

The data and the tests are files in the [releases](https://github.com/MelvTheGoat/Rollcast/releases) of this repo. The tests run in the workflow [`learn.yml`](../.github/workflows/learn.yml).

```bash
uv run python -m pipeline.results --data work/cars --tests work/learn/tests.parquet
```
