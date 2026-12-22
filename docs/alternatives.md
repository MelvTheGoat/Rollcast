# Other tools

Checked on 22 December 2026. This page uses only what each tool says in public on the linked page. We did not test the tools. A blank or a "not stated" does not mean that a tool cannot do something. It means that we did not see it on that page.

Rollcast is not the first tool in this area and not the only one. If something here is wrong or out of date, please open an issue.

## Free tools

| Tool | What it says it does | What the user must bring | How it runs |
|---|---|---|---|
| [eqlx-ifrs9](https://pypi.org/project/eqlx-ifrs9/) 0.2.0 | IFRS 9 stages, 12-month and lifetime loss, scenarios, a check of reported figures, and the change between two dates | Chances of default, loss rates and scenarios. Its page says it does not estimate them and does not forecast the economy | Python library, command line, read-only MCP server |
| [creditriskengine](https://pypi.org/project/creditriskengine/) 0.31.0 | IFRS 9, CECL and bank capital rules, tools to build default and loss models, roll rate tables and charge-off projection | Python skills and the choice of method | Python library |
| [transitionMatrix](https://pypi.org/project/transitionMatrix/) 0.5.1 | Learns and shows how things move between states over time. Last release: February 2022 | Python skills and event data | Python library |
| [absbox](https://pypi.org/project/absbox/) 0.52.8 | Cash flow models for loan pools and the bonds built on them, including car loans | Python skills and assumptions about how the pool will perform | Python library with an open engine |
| [SCALE](https://www.supervisionoutreach.org/cecl/scale), from the Federal Reserve | A spreadsheet that estimates the CECL allowance from loss rates of other banks | Bank totals and judgement. Made for banks under 1 billion US dollars in assets | Spreadsheet |
| [ELE](https://www.supervisionoutreach.org/cecl/ele), from the Federal Reserve | A spreadsheet that automates one CECL method, based on average remaining life | Loan-level data and assumptions | Spreadsheet with open formulas |
| [Simplified CECL Tool](https://ncua.gov/regulation-supervision/regulatory-compliance-resources/cecl-accounting-standards/simplified-cecl-tool), from the NCUA | Estimates the CECL allowance with the same average-life method | Totals by loan type. Made for US credit unions under 100 million US dollars in assets | Spreadsheet |

## Paid tools and services

Prices were not stated on the pages we read.

| Tool | What it says it does |
|---|---|
| [dv01](https://www.dv01.co/) | Loan-level data, checks, reports, cash flow tools and car loan benchmarks for lenders and investors |
| [CreditFlow](https://creditflowresearch.com/us-abs-loan-level-data-on-edgar) | Turns the US loan-level filings into CSV files, with summary tables. Full access needs its Professional plan |
| [Moody's structured finance tools](https://ma.moodys.com/rs/961-KCJ-308/images/SF%20Brochure-%20Resource.pdf?version=0) | Cash flow engine, loan-level data, chances of default and forecasts under scenarios |
| [SAS expected credit loss](https://www.sas.com/en/solution-briefs/expected-credit-loss-process-optimization-114017.html) | IFRS 9 and CECL process for banks, with ready-made models that include roll rates |

## Where Rollcast aims to be different

These are goals. The README shows which ones work today.

1. It learns default, recovery and payment patterns from monthly loan history, so the user does not have to type them in.
2. It forecasts cash as well as losses.
3. It tests itself on the user's own past months and shows the error in money.
4. Its public forecasts are saved before the results are known, so anyone can check them.
5. The loan file stays on the user's computer, and anyone can prove it.

Some of these tools do one or more of these things. For example, creditriskengine has roll rate tables, and Moody's and dv01 cover cash flows. We have not seen all five together on the pages above, but we did not check every tool in the market.

## When another tool is the better choice

- You already have trusted chances of default and need a careful IFRS 9 calculation: look at eqlx-ifrs9.
- You need bank capital rules: look at creditriskengine.
- You need to model the bonds, not only the loans: look at absbox.
- You are a small US bank or credit union and want the method your supervisor explains: look at SCALE, ELE or the Simplified CECL Tool.
- You need a signed contract, support staff or formal sign-off from a vendor: look at the paid tools.
