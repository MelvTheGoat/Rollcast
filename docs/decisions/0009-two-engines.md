# 9. Two engines that must give the same answers

Date: 23 December 2026

## Decision

1. The engine is written twice: in Python for large jobs and other programs, and in TypeScript for the browser.
2. The rules that can be data are shared files, read by both. See [decision 5](0005-one-set-of-rules.md).
3. Both must pass the same examples in `tests/cases`.
4. On every push, both run on random books, many of them messy, and must agree on every number to within one part in ten million.
5. The browser engine unpacks Excel files itself. Parquet files use the small `hyparquet` package.

## Why

- Python in the browser would mean a download of tens of megabytes before the first result.
- The comparison finds mistakes that a single engine would hide. While it was built, it showed a difference in how missing rates were filled and an order of late loans that came down to rounding.
- The version of the usual Excel package on npm has known security problems ([1](https://github.com/advisories/GHSA-4r6h-8v6p-xvw6), [2](https://github.com/advisories/GHSA-5pgg-2g8v-p4x9)), checked on 23 December 2026. A loan file needs only text, numbers and dates, and browsers can already unzip.

## What it costs us

- Each change to a rule must be made twice.
- The browser cannot read the old `.xls` type, `.xlsb`, or files with a password. The page says so and asks for `.xlsx` or CSV.

To compare more books:

```bash
make match BOOKS=500
```
