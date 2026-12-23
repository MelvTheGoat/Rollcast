# 22. How the model and the simple methods are compared

23 December 2026

## The problem

Every forecast method can be too high or too low for years. A simple fix is to look at its past errors and correct for them. If only one side of a comparison gets this help, the result means little.

## Decision

- **The simple methods are corrected.** If a method was too low for the pools of the past, its new forecast is raised by that share. Only results that were known on the day of the forecast count. This helps in most cases, but not in all.
- **Our model is not corrected.** It already compares itself with the last six months of each pool. A second correction on top made it worse in most of our tests, and only a little better for net losses one and three months ahead.
- **We show both ways.** The [results page](../results.md) has the errors of every method with and without the correction. So a reader can check that we did not pick the way that flatters the model.
- **We compare with the best simple method,** not with the weakest one. We also list each year, lender and credit score group in which that simple method was better.

## What this costs us

The gain of the model looks smaller than it would against simple methods without help. We think that is the honest number.
