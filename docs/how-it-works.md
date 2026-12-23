# How it works

This page follows one forecast from the loan file to the totals. Every rule here is in the code under [`src/rollcast`](../src/rollcast), and small examples worked out by hand are in [`engine.json`](../tests/cases/engine.json).

## 1. Learn how loans move

Each open loan is in one of five groups: on time, or one of four [late bands](glossary.md#late-band). In the next month or week it can stay, move to another group, default, or be paid off.

We count these moves in the file and turn them into chances. Two things are done to the counts:

- **Mixing.** The counts are mixed with a starting point, so that a group with few loans still gets sensible chances. The result shows how much weight your own loans have.
- **Order.** With few loans, luck can make a very late group look safer than a less late one. When that happens, the two groups are averaged.

A loan that makes its last planned payment counts as on time, not as an early payoff.

The starting point depends on your settings:

| Starting point | When | Weight |
|---|---|---|
| Built-in model | Monthly files. This is the normal case | 40 loans for each group |
| Your own table | You typed one in | 50 loans for each group |
| Starter table | Weekly files, or if you switch the model off | 2 loans for each group |

### The built-in model

There are two: one learned from public US car loans, and one from [US small business loans backed by the SBA](data.md). The loan type in your file picks one, and you can pick another in the settings.

The car loan model gives each loan its own chances. It looks at how late the loan is and was, how much was paid lately, the interest rate, credit score, loan age, months left, and the loan against the value of the car. A fact that your file does not have is left empty. The model never uses a place, age, sex or anything else about the person.

The small business model knows only loan age and months left. The SBA files show how a loan ended, but not whether it was late before that.

Your own last six months of moves then correct the model. If your on-time loans fall behind twice as often as the model says, and you have many loans, the forecast follows your loans.

With fewer than three snapshots, a monthly file gets a forecast from the model alone. It is marked as not tested on your loans.

## 2. Learn how much is paid

For each kind of move we compare what was paid with what was due. A loan that goes from 60 days late to on time has made about three payments. The days alone tell us that, and the amounts in the file correct it.

If the file has no column for amounts paid, the drop in the balance is used.

## 3. Learn what comes back after a default

We follow each default seen in the file and add up the money that came in later, month by month, as a share of the balance that failed. With the car loan model, few defaults are mixed with what came back on public car loans. If there is no such guide and the file shows no such money, we count nothing back and say so. You can type in a share.

## 4. Move the book forward

Each loan is moved forward one step at a time. For each group we keep the chance that the loan is there and the balance expected there. Then:

- Cash is principal, interest and recoveries.
- Net loss is defaults less recoveries.
- The opening balance less principal and defaults is always the closing balance. A test checks this on random books.

A loan that is late does not build up extra interest on its missed payments. A lender that charges late fees or interest on interest will collect a little more than we show.

## 5. A better or worse economy

Each [scenario](glossary.md#scenario) sets how far unemployment rises. It reaches its peak after 12 months, stays there for 12 and is back after another 24.

By default, one extra point of unemployment raises defaults over two years by about 15%. [Decision 8](decisions/0008-unemployment-effect.md) says where that comes from. The table of moves changes so that loans fall behind more often. A worse economy can never lower losses. A test checks this too.

## 6. The likely range

The range adds up three reasons why a forecast can be wrong:

1. **Months differ.** The forecast is run 200 times. Each run picks past months from your file at random and lets the book move as it did in those months. The spread shows how much your months differ.
2. **Loans are few.** If one default is expected, none or two are just as normal. This matters most for a small book, or one with a few large loans.
3. **Such forecasts are usually off by some share,** even for a large book, because the next year is not like the last one. We measured the share on samples of public car loans: [the test on small books](results.md).

Each reason is a distance from the forecast. The range uses the root of the sum of their squares, because it is rare that all three go wrong in the same direction at once.

The range needs three snapshots or more. It does not cover a crisis that is worse than the ones in the test. Use the [scenarios](#5-a-better-or-worse-economy) for that.

## 7. The provision

The [provision](glossary.md#provision) is the money to set aside for losses.

- **IFRS 9.** Stage 1 loans count the loss from loans that fail in the next 12 months. Stages 2 and 3 count the loss over the whole life of the loan.
- **CECL.** Every loan counts the loss over its whole life.

For stage 1, a loan fails when it reaches the stage 3 line, which is 90 days late at most. Its loss is counted in full, even if the default itself comes later. If the stage 3 line falls inside a late band, the next band is used.

Later losses are turned into today's money at the loan's own rate. Each scenario is worked out on its own, and the results are added with their weights.

Loans that are in default but still on the books are in stage 3. Their provision is the balance less the money that is still expected back.

## 8. The test on your own past

With six or more months, the last three are hidden. The file is checked again as it was before them, a forecast is made, and it is compared with what happened. Next to it is a simple method: the average of the three months before.

Three months is a short test. One large default can decide it, so look at the size of the error and not only at who won.

## 9. Late loans

Late loans are ranked by money at risk in the next step. That is the balance, times the chance that the loan gets worse, times the loss expected if it does. This is not a claim that a call would save that money.

With the car loan model, each late loan also shows up to three reasons. For each reason we give the loan the middle value of your book, for example the middle credit score, and see how much its chance of getting worse falls. The reasons with the biggest effect are shown. They say what the model looked at, not what caused the late payment.

## 10. Why a forecast changed

The forecast is made twice: once with what was known at the last snapshot, and once with what is known now. Then we go from the old one to the new one in five steps and change one part at a time:

1. **Size.** More or less money is owed.
2. **Lateness.** More or fewer loans are late.
3. **The loans.** Their rates, age, time left or past are different.
4. **The moves.** Loans now fall behind, catch up or pay off more or less often.
5. **Recoveries.** More or less comes back after a default.

What each step changes is the size of that cause, so the five always add up to the whole change. We show the three largest. The order of the steps is fixed. Another order would give slightly different sizes, because the causes also work together.

## 11. Does contact help?

A loan file cannot show whether a call brings money in. Some borrowers would have paid anyway. A fair test needs two groups that differ only by chance.

- **The split.** The late loans are ranked by money at risk and cut into blocks of neighbours, for example five at a time. One loan of each block is picked at random and waits. So both groups hold large and small risks alike. The groups file holds the seed, which is the number that decides the picks, so anyone can repeat the split.
- **The comparison.** Later you open a newer loan file and add the groups file. For each loan we add up what was paid since the split. If the file has no amounts, we use the drop in the balance. We also look at which loans went into default.
- **The answer.** We show the difference and a range that holds the true difference in about 19 of 20 tests. If the range includes zero, we say that luck alone could explain it. With fewer than 30 loans in a group we give no answer.

The picks use the rank and chance only. No place, age, sex or similar fact is used. Send every letter that the law or the contract asks for to both groups.
