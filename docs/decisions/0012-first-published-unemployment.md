# 12. Use US unemployment as first published, not state figures

Date: 23 December 2026

## Decision

The models use US unemployment from the Philadelphia Fed, which keeps every version that was published. They do not use state unemployment.

## Why

State unemployment is changed every year, sometimes for many years back. A model that learns from today's figures would know things that nobody knew at the time, and its test results would look too good.

The Bureau of Labor Statistics keeps its old state reports, but its site refuses automatic reading. We respect that. FRED has the old versions, but its terms do not allow our use, see [decision 2](0002-economic-data-without-fred.md). We found no other free source.

## What it costs us

A pool with many loans in one state may react to a local downturn that the US figure does not show. If a free source of first-published state figures appears, we will test whether it helps.

The Philadelphia Fed file has one version for each quarter, from the middle of the quarter. A forecast may therefore use an unemployment figure that is up to three months older than the newest one.
