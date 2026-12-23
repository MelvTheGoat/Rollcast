# Data

This page lists each data source, its terms and what we checked. More detail about the car loans, with the pools we left out, is in [Car loan data](car-loan-data.md).

## Sources

| Source | What it gives | Terms | Cost |
|---|---|---|---|
| Form ABS-EE at the [SEC](https://www.sec.gov/search-filings), from the public copy by [DenyTranDFW](https://huggingface.co/DenyTranDFW) | Every loan in public US car loan pools, every month | Public filings. The copy says "gpl" as its licence. [Why we use the copy](decisions/0011-car-loans-from-a-public-copy.md) | 0 |
| [SBA 7(a) and 504 loans](https://data.sba.gov/dataset/7a-504-foia) | Loans to US small businesses, with their final outcome | US government work | 0 |
| [Philadelphia Fed](https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/ruc) | US unemployment as it was first published, back to 1965 | Free download | 0 |
| [Federal Reserve H.15](https://www.federalreserve.gov/datadownload/) | Interest rates | Free download | 0 |
| [Federal Reserve 2026 stress test](https://www.federalreserve.gov/supervisionreg/dfa-stress-tests-2026.htm) | Baseline and severe paths for the economy, from the first quarter of 2026 to the first quarter of 2029 | Free download | 0 |
| [Bureau of Labor Statistics](https://www.bls.gov/developers/) (BLS), not loaded yet | Used car prices. It needs a free key | [Public domain](https://www.bls.gov/opub/copyright-information.htm). Name BLS as the source | 0 |

## Where our copies are

The cleaned data is in the [releases](https://github.com/MelvTheGoat/Rollcast/releases) of this repo, as Parquet files:

| Release | What is in it |
|---|---|
| `car-loans` | Monthly totals and moves for each pool, and the outcome of the checks |
| `car-facts` | One file for each pool, with the facts of each loan at the start |
| `car-months` | One file for each pool, with what happened to each loan in each month |
| `small-business` | Small business loans, without names and addresses |
| `economy` | Unemployment as first published, interest rates and the stress test paths |

## Small business loans

The files name each business and its address. We drop those columns while loading, before anything is saved. What stays is one row for each loan, with its months, amount, term, rate, state, the first two digits of its industry code, and how it ended. We only publish sums over many loans.

These loans cover the downturns of 2001 and 2008, which the car loans do not. There are 2,207,426 loans, up to 30 September 2026. In 1,897,786 of them with clear dates, there were about 12% more charge-offs for each extra point of unemployment ([script](../pipeline/small_business_model.py)). That is close to the 15% that we take from [US bank data](decisions/0008-unemployment-effect.md). They are a different kind of loan, so we use them as a second opinion only.

## Sources we do not use

- **FRED.** Its [terms](https://fred.stlouisfed.org/legal/) do not allow use in connection with training a model, or storing its data. See [decision 2](decisions/0002-economic-data-without-fred.md).
- **Freddie Mac loan data.** Its terms limit sharing products built from it.

## Limits of free services

Checked on 22 December 2026.

| Fact | Result |
|---|---|
| Cloudflare Pages, [free plan](https://developers.cloudflare.com/pages/platform/limits/) | 25 MiB for each file, 20,000 files, 500 builds a month. Requests for static files are [free and unlimited](https://developers.cloudflare.com/pages/functions/pricing/) |
| [GitHub releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) | Each file must be under 2 GiB, with at most 1,000 files in a release. No limit on total size or downloads |
| [GitHub Actions](https://docs.github.com/en/actions/reference/limits) | Free on standard machines for public repos. 6 hours for each job, 20 jobs at once, 256 jobs in one run |
| [GitHub machines](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) for public repos | 4 processors, 16 GB of memory, 14 GB of disk |
| `onnxruntime-web` 1.31.1 | The `wasm` entry uses a 14.2 MiB file. Two of its other builds are 27.4 and 28.2 MiB, over the 25 MiB limit |
| DuckDB for browsers | 34.0 to 39.4 MiB, over the limit |
