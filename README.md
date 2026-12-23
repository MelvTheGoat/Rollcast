# Rollcast

A free tool that forecasts loan defaults, losses and collections cash from a loan file.

**Status: being built.** The lender tool works in the browser with your own loan history. There are no trained models or public forecasts yet. The table below shows what works.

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
| Loan file format, checks and sample files | Done, in Python |
| Forecast engine in Python | Done, using your own loan history |
| Forecast engine in the browser | Done, tested against the Python engine |
| Lender tool, all seven steps in the browser | Done, using your own loan history |
| Car loan data and public forecasts | Next |
| Trained models | Not started |
| Command line, local API, Docker and MCP server | Not started |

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

You need [uv](https://docs.astral.sh/uv/). This reads a sample file, checks it, and prints the cash and net loss expected each month:

```bash
git clone https://github.com/MelvTheGoat/Rollcast
cd Rollcast
uv run python - <<'END'
from pathlib import Path
from rollcast.forecast import make_forecast
from rollcast.loans import check_loans
from rollcast.mapping import guess_mapping
from rollcast.reader import read_table

table = read_table(Path("web/public/samples/sample-car-loans.csv"))
checked = check_loans(table, guess_mapping(table).mapping)
for problem in checked.problems:
    print(problem.level, problem.check, problem.count, problem.rows[:5])
result = make_forecast(checked)
for step in result["scenarios"][0]["steps"]:
    print(step["date"], round(step["cash"]["value"]), round(step["net_loss"]["value"]))
print("provision", round(result["provision"]["total"]))
END
```

To use your own file, change the path. [The loan file](docs/loan-file.md) says which columns you need. A forecast needs at least three months of history.

## Results

There are no results yet. When there are, a script in this repo will write them, on months the model never saw. We will also show where Rollcast does badly.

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

- It learns only from your own history so far. There are no trained models yet.
- The likely range covers only what your own file has seen. See [how it works](docs/how-it-works.md#6-the-likely-range).
- One file must use one currency, and loans must have an end date. See [more limits](docs/loan-file.md#known-limits).
- The built-in models will learn from US car loans and US small business loans. If your loans are different, the result page will say so.

## Docs

- [How it works](docs/how-it-works.md): from the loan file to the totals
- [The loan file](docs/loan-file.md): columns, checks and sample files
- [Settings](docs/settings.md): what you can change
- [Result format](docs/result-format.md): what comes out
- [Privacy](docs/privacy.md): why your file stays on your computer, and how to check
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
