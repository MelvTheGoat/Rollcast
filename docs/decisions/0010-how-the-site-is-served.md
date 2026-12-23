# 10. How the site is built and served

Date: 23 December 2026

## Decision

1. The site is a set of plain files. There is no server program.
2. After the checks pass on `main`, the same files go to each host that is set up: Cloudflare Pages, GitHub Pages, or both. A host that is not set up is skipped with a note, and the checks still pass.
3. The privacy rules are written in the page itself. Cloudflare also gets them as headers.
4. The worker starts from an address made in the page, so it takes over the rules of the page.
5. A small script keeps a copy of the site in the browser, so the tool works without the internet.

## Why

- GitHub Pages needs no extra account, so the site can go live before a Cloudflare account exists.
- GitHub Pages cannot send our own headers. Without points 3 and 4, a worker there would follow no rules at all. The browser tests run without the headers, so they test this harder case.
- With both hosts, one can fail and the site is still there.

## What it costs us

- The rule that stops other sites from showing our page in a frame only works as a header, so it does not hold on GitHub Pages.
- The policy allows small WebAssembly programs, because the Parquet reader uses one to unpack files.
