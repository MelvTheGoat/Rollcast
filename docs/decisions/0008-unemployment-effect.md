# 8. How much defaults rise with unemployment

Date: 23 December 2026

## Decision

One extra point of unemployment raises defaults over two years by about 15%. The user can change it.

## Why

We compared yearly changes in US consumer loan losses with yearly changes in unemployment. Both come from the Federal Reserve: [charge-off rates at all commercial banks](https://www.federalreserve.gov/releases/chargeoff/chgallsa.htm) and the [history file of the 2026 stress test](https://www.federalreserve.gov/supervisionreg/dfa-stress-tests-2026.htm).

This command repeats the work:

```bash
uv run python -m tools.measure_unemployment_effect
```

On 23 December 2026 it gave this rise in losses for each point:

| Loans | Without 2020 to 2022 | All years |
|---|---|---|
| All consumer loans | 0.151 | 0.067 |
| Credit cards | 0.170 | 0.078 |
| Other consumer loans | 0.105 | 0.047 |

We use the first number. In 2020 unemployment jumped while help payments held losses down, so those years hide the link. Leaving them out is a choice, and it makes the effect larger, which is the careful side for a provision.

## What it costs us

- This is a link between two averages for US banks. It is not proof of cause, and other countries and loan types will differ.
- It measures losses, and we use it for defaults.
- The user's own history is usually too short to measure this. The small business data will give a second view, because it covers 2008.
