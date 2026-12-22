# 1. Run the forecast in the browser

Date: 22 December 2026

## Decision

The lender tool runs fully in the visitor's browser. The site is only static files on Cloudflare Pages. Large data jobs run on GitHub Actions, and large files are stored in GitHub releases.

## Why

- There is no server to pay for, so the monthly cost stays at 0.
- The loan file never leaves the user's computer. A lender does not have to trust us with it.
- Nothing goes to sleep or falls over when many people visit.

## What it costs us

- Every file on the site must be under 25 MiB. This rules out DuckDB in the browser and most builds of `onnxruntime-web`.
- We need the same engine twice, in Python and in TypeScript. Tests must prove that both give the same results.
- Speed depends on the user's computer.
