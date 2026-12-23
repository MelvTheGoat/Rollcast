# 5. Keep the rules for the loan file in shared JSON files

Date: 23 December 2026

## Decision

The columns, checks, statuses, settings and result format live in JSON files in `src/rollcast/spec`. Python reads them, and the website will read the same files. The tables in the docs are written from them. The test cases for the checks are also JSON files, in `tests/cases`.

## Why

- Two engines with two copies of the rules would slowly drift apart.
- Both engines can run the same test cases.
- The docs cannot go out of date. A test fails if they do.

## What it costs us

The rules must be simple enough to work the same way in both languages.
