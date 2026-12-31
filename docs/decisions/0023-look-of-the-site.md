# 23. How the site looks

24 December 2026

## The problem

The site worked but had no look of its own. A visitor saw plain text and blue links, and had to choose a file before seeing what the tool gives back. People trust a page less when it looks unfinished.

## Decision

**Three colours, each with one job.** Charcoal (`#1a1919`) for the top of a page and for charts. Stone (`#f6f4f2`) for reading and tables. Lime (`#e4f222`) for the main button of a step and for the forecast in a chart. Visitors who set their computer to dark get charcoal everywhere. Printed reports are white.

**Lime is never text on stone.** Its contrast there is about 1.1 to 1, and [the usual rule](https://www.w3.org/TR/WCAG22/#contrast-minimum) asks for 4.5. That is why charts have a charcoal panel.

**One typeface,** Archivo, wide for headings and normal for text. It is free under the SIL Open Font License. We serve the file ourselves, so no other company sees a visitor.

**The first page shows a real result.** The card has the forecast for our made-up car loans, worked out by the tool. A test fails if its numbers are out of date.

## Rules we follow

- One main button in each step. Buttons that remove something are quiet.
- Lines of text stay at about 75 characters.
- Lists are lists. A box is used only for something separate: a chart, a warning, the place to drop a file.
- No moving effects, stock pictures, badges or quotes from customers we do not have.
- Buttons are at least 44 pixels high, and the outline of the chosen part is always visible.
- Phones get their own layout, not a smaller copy: less space, buttons in equal columns, key numbers two by two, and a bar that leads to the main parts of a result. Tables fit the width without sliding, from 320 points wide up, also on a phone held sideways. A long list starts closed, but a problem that needs an answer is always open.
- Colour is never the only sign. Chart series have names, and each chart has a table.

Tests check contrast, names and page width on a laptop and a phone, in light and dark. Low contrast is the most common fault on home pages, says [the WebAIM Million report](https://webaim.org/projects/million/).
