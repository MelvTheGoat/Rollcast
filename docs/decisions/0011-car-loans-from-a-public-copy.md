# 11. Load car loans from a public copy for now

Date: 23 December 2026

## Decision

We load the car loan filings from the public Parquet copy by [DenyTranDFW](https://huggingface.co/DenyTranDFW) on Hugging Face. Our reader also reads the SEC's own XML files, and both give the same table. We keep the cleaned loans, not the raw files.

## Why

The SEC wants a contact email in every request. We do not have one set up yet, so we do not ask the SEC for anything in bulk. The copy holds the same filings, needs no key and is updated often.

We compared two pools with the lenders' own monthly reports on the SEC site. Exeter 2022-3 for October 2026 matched to the cent: balance at the start and end, charge-offs, and each late group. CarMax 2021-3 for August 2025 was 0.004% below the lender's balance. The numbers are in `tests/pipeline/test_lender_report.py`.

## What it costs us

The copy has faults that the original filings do not have:

- Some files lost columns that are empty for most loans, such as charge-offs, money that came back, and extensions. We treat a lost column as not known, never as zero. If a loan is marked as charged off but the amount is lost, we use the balance that was left.
- Some months are missing. The month after a missing one holds two months of losses, so we mark it and leave it out of all tests.
- The day of filing is mostly missing. We treat a month as known at the end of the month after it.

When the secret `SEC_CONTACT_EMAIL` is set, the job also reads the lenders' reports and compares every pool and month.
