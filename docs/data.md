# Data

This page lists each data source, its terms and what we checked. No data has been loaded yet. Results of the checks against the lenders' own totals will be added here when the data work is done.

## Sources

| Source | What it gives | Terms | Cost |
|---|---|---|---|
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data), form ABS-EE | Every loan in public US car loan pools, every month | Public filings. At most 10 requests per second, with a name and contact email in each request | 0 |
| [SBA 7(a) and 504 loans](https://data.sba.gov/dataset/7a-504-foia) | Every loan since 1991, with its final outcome | US government work | 0 |
| [Bureau of Labor Statistics](https://www.bls.gov/developers/) (BLS) | Unemployment by state and used car prices | [Public domain](https://www.bls.gov/opub/copyright-information.htm). Name BLS as the source | 0 |
| [Philadelphia Fed](https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/ruc) | US unemployment as it was first published, back to 1965 | Free download. Exact terms still to be checked | 0 |
| [Federal Reserve H.15](https://www.federalreserve.gov/datadownload/) | Interest rates | Free download. Exact terms still to be checked | 0 |
| [Federal Reserve 2026 stress test](https://www.federalreserve.gov/supervisionreg/dfa-stress-tests-2026.htm) | Baseline and severe paths for the economy, from the first quarter of 2026 to the first quarter of 2029 | Free download | 0 |

## Sources we do not use

- **FRED.** Its [terms](https://fred.stlouisfed.org/legal/) do not allow use in connection with training a model, or storing its data. See [decision 2](decisions/0002-economic-data-without-fred.md).
- **Freddie Mac loan data.** Its terms limit sharing products built from it.

## What we checked on 22 December 2026

| Fact | Result |
|---|---|
| The rule for car loan data, 17 CFR 229.1125, Item 3 | Read in the [official rule text](https://www.ecfr.gov/current/title-17/chapter-II/part-229/subpart-229.1100/section-229.1125). It covers scheduled payment, amount paid, extensions, recoveries and credit score |
| Access to SEC filings | Not tested yet. The SEC wants a contact email, so the first scheduled run will test it |
| SBA files | Six CSV files with data to 30 September 2026, about 1.0 GB in total |
| Stress test files | Baseline and severely adverse CSV files are there |
| Cloudflare Pages, [free plan](https://developers.cloudflare.com/pages/platform/limits/) | 25 MiB for each file, 20,000 files, 500 builds a month. Requests for static files are [free and unlimited](https://developers.cloudflare.com/pages/functions/pricing/) |
| [GitHub releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) | Each file must be under 2 GiB, with at most 1,000 files in a release. No limit on total size or downloads |
| [GitHub Actions](https://docs.github.com/en/actions/reference/limits) | Free on standard machines for public repos. 6 hours for each job, 20 jobs at once, 256 jobs in one run |
| [GitHub machines](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) for public repos | 4 processors, 16 GB of memory, 14 GB of disk |
| `onnxruntime-web` 1.31.1 | The `wasm` entry uses a 14.2 MiB file. Two of its other builds are 27.4 and 28.2 MiB, over the 25 MiB limit |
| DuckDB for browsers | 34.0 to 39.4 MiB, over the limit |
| Public copy of the car loan filings by [DenyTranDFW](https://huggingface.co/DenyTranDFW) | Still there. Its files say "gpl" as the licence. We would use it only if the SEC refuses GitHub's machines |

Known data problems, such as repeated charge-off amounts, still have to be checked against the filings. The size estimate of about 160 MB for each monthly file, and about 44 times smaller as Parquet, comes from a [student project's README](https://github.com/BigDataIA-Fall-26-Team-2/DAMG-7245-Final-Project-Team-2). We will measure this ourselves when we load the data.
