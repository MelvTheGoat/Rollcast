# Provision settings

The [provision](glossary.md#provision) is the money set aside for loans that may not be paid back. This page explains each choice, so that you and your accountant can agree on it. Rollcast works out a number. You and your accountant own the final provision, and this page is not accounting advice.

All settings are in the settings form on the page and in the [settings file](settings.md). The workbook shows every loan with its stage, its loss in each scenario and the weights, with formulas up to the total.

## Style

| Style | Used in | What each loan counts |
|---|---|---|
| `ifrs9` | Most countries | Stage 1: the loss from loans that fail in the next 12 months. Stages 2 and 3: the loss over the whole life |
| `cecl` | United States | The loss over the whole life, for every loan |

## Stages, for IFRS 9 only

| Setting | Default | Latest allowed | Meaning |
|---|---|---|---|
| `stage_2_days` | 30 days late | 30 | From here a loan has clearly more risk than at the start |
| `stage_3_days` | 90 days late | 90 | From here a loan counts as failed |

The limits come from the standard. IFRS 9 presumes a clear rise in risk at more than 30 days late (paragraph 5.5.11) and a default at 90 days late at the latest (paragraph B5.5.37). You can choose earlier days, not later ones.

**What we do not see.** IFRS 9 also asks you to move a loan to stage 2 for other signs, such as a job loss, a changed contract or a watch list. A loan file does not show these. If you have such loans, look at them on your own.

## Later losses in today's money

| Setting | Meaning |
|---|---|
| `loan_rate` (default) | A loss that comes later counts for less. The loan's own interest rate is used, as IFRS 9 asks. The rate in your file is used, which may differ a little from the effective rate that includes fees |
| `none` | A loss counts in full, whenever it comes. CECL allows this in some methods |

## Scenarios and weights

There are three: base, adverse and severe. For each you can set how far unemployment rises, how recoveries change, and how early payoffs change. The provision is worked out for each scenario and then added up with the weights. The weights must add up to 100%.

The default weights are our choice, not a rule. Set your own and write down why.

## Money that comes back after a default

If you leave the recovery share empty, it is learned from your file. If you type one in, it replaces what was learned. A sale of collateral counts only if it is in the file as money received.

## Questions an auditor may ask

| Question | Where to find the answer |
|---|---|
| Which loans are in each stage? | Workbook, sheet "Loans" |
| How is the total made up? | Workbook, sheet "Provision". It has formulas, not only numbers |
| How well did the method work before? | Workbook and page, the test on your own past |
| How much of this comes from our own loans? | Page, step 4, the weight of your own loans |
| How was the model made? | [How it works](how-it-works.md) |
| Which settings were used? | The settings file. The same file and settings always give the same provision |
