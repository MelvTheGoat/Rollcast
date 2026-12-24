// The forecast of the car loan sample that the first page shows, worked out by the tool itself.
// Run in the web folder: node tools/make-preview.ts. A test fails if the numbers are out of date.

import { openAsBlob, writeFileSync } from "node:fs";
import type { Preview } from "../src/steps/SamplePreview.tsx";
import { Tool } from "../src/tool.ts";

export async function makePreview(): Promise<Preview> {
  const tool = new Tool();
  const file = new File([await openAsBlob("public/samples/sample-car-loans.csv")], "sample-car-loans.csv");
  const { settings } = tool.check((await tool.open(file)).mapping, null, null);
  const { book, scenarios, late_loans } = await tool.forecast(settings);
  const steps = scenarios[0]?.steps ?? [];
  return {
    loans: book.loans,
    late: late_loans.length,
    dates: steps.map(({ date }) => date),
    cash: steps.map(({ cash }) => Math.round(cash.value)),
    net_loss: Math.round(steps.reduce((sum, step) => sum + step.net_loss.value, 0)),
  };
}

if (import.meta.main) writeFileSync("src/steps/preview.json", `${JSON.stringify(await makePreview(), null, 2)}\n`);
