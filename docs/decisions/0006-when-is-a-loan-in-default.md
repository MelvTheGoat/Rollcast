# 6. When is a loan in default

Date: 23 December 2026

## Decision

1. If the lender marks a loan as written off, or the file has a charged-off amount, it is a default.
2. If not, a monthly loan is a default at 180 days late. A weekly loan is a default at 90 days late.
3. For the provision, a loan moves to stage 3 at 90 days late at the latest, whatever the default setting is.
4. The user can change the days.

## Why

- The lender's own mark says when the loan really failed, so it comes first.
- US bank supervisors ask banks to write off loans with fixed payments at 120 days late, and open-ended loans such as credit cards at 180 days late. The source is the [2000 policy on retail credit](https://www.federalregister.gov/documents/2000/06/12/00-14704/uniform-retail-credit-classification-and-account-management-policy). We use the later one as the fallback, so that a loan at 120 days with no mark is still shown in its own late band.
- IFRS 9 presumes that a default happens no later than 90 days late. Rule 3 keeps the provision in line with that.

## What it costs us

With 180 days, a lender that gives no marks sees defaults later than under a 90-day rule. The setting is shown on the result, and the user can lower it by moving the late bands too.
