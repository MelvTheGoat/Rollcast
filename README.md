# Rollcast

A free tool that forecasts loan defaults, losses and collections cash from a loan file.

**Use it here: [rollcast.pages.dev](https://rollcast.pages.dev).** It opens in the browser and needs no account. See also the [track record](https://rollcast.pages.dev/track-record).

[![The first page of Rollcast, with the forecast of a made-up car loan book](docs/first-page.png)](https://rollcast.pages.dev)

**Status: it works, and it is new.** You can use the lender tool today. The first public forecasts for US car loan pools were saved on 23 December 2026. They will be scored when the real numbers arrive.

## What it does

Lenders ask the same questions each month:

- How much cash will come in over the next 1 to 12 months?
- Which loans are likely to go bad, and how much will we lose?
- How much should we set aside for losses? This is the [provision](docs/glossary.md#provision).
- What happens if the economy gets worse?
- Which late accounts should the team look at first?

## Who it is for

- **Lenders.** Open the website, drop in a loan file and get a report. No account and no payment. The file stays on your computer.
- **Analysts and investors.** See a forecast for each public US car loan pool, next to what really happened.

It is made to work in any country and any currency.

## What works today

| Part | State |
|---|---|
| Project setup and checks | Done |
| Loan file format, checks and sample files | Done, in Python |
| Forecast engine in Python | Done |
| Forecast engine in the browser | Done, tested against the Python engine |
| Lender tool in the browser | Done, with your own loan history and two built-in models |
| Car loan data | Done: 503 pools and 30 million loans. [Details](docs/car-loan-data.md) |
| Public forecasts | First ones saved on 23 December 2026. [Track record](docs/track-record.md) |
| Trained models | Done: a car loan model that learned from all pools we use, and one for small business loans. [Models](docs/models.md) |
| Command line, local API, Docker and MCP server | Done. [Run it yourself](docs/run-it-yourself.md) |
| Pages for the track record, monthly job, monitoring | Done. [How it is run](docs/operations.md) |

## Try it today

### In the browser

You need Node 22.18 or later. This builds the site and opens it on your own computer:

```bash
git clone https://github.com/MelvTheGoat/Rollcast
cd Rollcast/web
npm ci
npm run build
npm run preview
```

Open the address it prints. Drop in a loan file, or pick one of the three samples. Your file [stays on your computer](docs/privacy.md).

### From Python

You need [uv](https://docs.astral.sh/uv/). This checks a sample file and prints the cash, defaults and losses expected each month:

```bash
git clone https://github.com/MelvTheGoat/Rollcast
cd Rollcast
uv run rollcast check web/public/samples/sample-car-loans.csv
uv run rollcast forecast web/public/samples/sample-car-loans.csv
```

There are also `provision`, `backtest`, `explain` and `report`. Add `--json` for other programs, and `--help` to see everything. To use your own file, change the path. [The loan file](docs/loan-file.md) says which columns you need. With three or more months of history the forecast learns from your own loans. With less, it comes from a built-in model alone.

It also runs as a [local API, in Docker, or as a tool for an AI assistant](docs/run-it-yourself.md).

## Results

[Results](docs/results.md) is written by a script. It shows how forecasts did in past months, by lender and by year, next to three simple methods that many lenders use. It also shows how often the real number fell inside the range, and where the model does worse than a simple method.

## Run the checks yourself

You need [uv](https://docs.astral.sh/uv/), Node 22.18 or later, and `make`. The browser tests need Chromium once.

```bash
git clone https://github.com/MelvTheGoat/Rollcast
cd Rollcast
make setup
(cd web && npx playwright install chromium)
make
```

## Known limits

- The likely range covers only what your own file has seen. See [how it works](docs/how-it-works.md#6-the-likely-range).
- One file must use one currency, and loans must have an end date. See [more limits](docs/loan-file.md#known-limits).
- The built-in models learned from US car loans and US small business loans. If your loans are different, the result page will say so.

## Docs

- [How it works](docs/how-it-works.md): from the loan file to the totals
- [The loan file](docs/loan-file.md): columns, checks and sample files
- [Run it yourself](docs/run-it-yourself.md): commands, local API, Docker and MCP server
- [Settings](docs/settings.md): what you can change
- [Result format](docs/result-format.md): what comes out
- [Privacy](docs/privacy.md): why your file stays on your computer, and how to check
- [Glossary](docs/glossary.md): finance and model words in plain English
- [Results](docs/results.md): how forecasts did on past months
- [Models](docs/models.md): what they learn from, how they are tested and what they cannot do
- [Track record](docs/track-record.md): forecasts saved before the results are known
- [Provision settings](docs/provision-settings.md): each choice, for you and your accountant
- [Data](docs/data.md): sources and terms
- [Car loan data](docs/car-loan-data.md): how much there is, its faults and what is left out
- [Other tools](docs/alternatives.md): a fair comparison
- [Operations](docs/operations.md): cost, keys and limits
- [Decisions](docs/decisions/README.md): what we chose and why

## Cost

Running Rollcast costs 0 each month. See [operations](docs/operations.md#monthly-cost).

## Please note

This is not investment, legal or accounting advice. You and your accountant own the final provision.

## Licence

[Apache 2.0](LICENSE)
