# Rollcast

A free tool that forecasts loan defaults, losses and collections cash from a loan file.

**Status: being built.** Only the project setup is done. There is no forecast to try yet. The table below shows what works.

## What it will do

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
| Loan file format and sample files | Next |
| Forecast engine in Python and in the browser | Not started |
| Lender tool on the website | Not started |
| Car loan data and public forecasts | Not started |
| Trained models | Not started |
| Command line, local API, Docker and MCP server | Not started |

## Results

There are no results yet. When there are, a script in this repo will write them, on months the model never saw. We will also show where Rollcast does badly.

## Run the checks yourself

You need [uv](https://docs.astral.sh/uv/), Node 22.13 or later, and `make`. The browser tests need Chromium once.

```bash
git clone https://github.com/MelvTheGoat/Rollcast
cd Rollcast
make setup
(cd web && npx playwright install chromium)
make
```

## Known limits

- It cannot forecast anything yet.
- The built-in models will learn from US car loans and US small business loans. If your loans are different, the result page will say so.

## Docs

- [Glossary](docs/glossary.md): finance and model words in plain English
- [Data](docs/data.md): sources, terms and checks
- [Other tools](docs/alternatives.md): a fair comparison
- [Operations](docs/operations.md): cost, keys and limits
- [Decisions](docs/decisions/README.md): what we chose and why

## Cost

Running Rollcast costs 0 each month. See [operations](docs/operations.md#monthly-cost).

## Please note

This is not investment, legal or accounting advice. You and your accountant own the final provision.

## Licence

[Apache 2.0](LICENSE)
