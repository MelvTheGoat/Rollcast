// Run the browser engine on a folder of loan files, so it can be compared with the Python engine.
// Use: node tools/run-engine.ts <folder>
// For each file "x.csv" it reads "x.settings.json" if there is one, and writes "x.browser.json".

import { existsSync, openAsBlob, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { explainLastStep } from "../src/engine/change.ts";
import { makeForecast } from "../src/engine/forecast.ts";
import { checkLoans, type Loans } from "../src/engine/loans.ts";
import { guessMapping } from "../src/engine/mapping.ts";
import { readTable } from "../src/engine/reader.ts";
import { mergeSettings, type Changes } from "../src/engine/settings.ts";
import { statuses } from "../src/engine/spec.ts";
import { isoDate } from "../src/engine/values.ts";

function listLoans(loans: Loans): Record<string, unknown[]> {
  const numbers = ["balance", "days_late", "interest_rate", "scheduled_payment", "steps_left"];
  const list: Record<string, unknown[]> = {
    __row: [...loans.row],
    loan_id: Array.from(loans.loan, (loan) => loans.ids[loan]),
    snapshot_date: Array.from(loans.date, isoDate),
    period: [...loans.period],
    status: Array.from(loans.status, (place) => statuses[place]?.id),
    next_status: Array.from(loans.next, (place) => statuses[place]?.id ?? null),
  };
  for (const name of numbers) list[name] = [...(loans.numbers[name] ?? [])];
  return list;
}

async function run(path: string, name: string): Promise<unknown> {
  const settingsPath = path.replace(/\.\w+$/, ".settings.json");
  const settings = existsSync(settingsPath)
    ? mergeSettings(JSON.parse(readFileSync(settingsPath, "utf-8")) as Changes)
    : null;
  try {
    const table = await readTable(await openAsBlob(path), name);
    const { mapping, sure, dateOrderUnclear } = guessMapping(table);
    const checked = checkLoans(table, mapping, { settings, dateOrderUnclear });
    const found = {
      mapping,
      sure: [...sure].sort(),
      problems: checked.problems,
      loans: checked.loans && listLoans(checked.loans),
    };
    try {
      const result = await makeForecast(checked);
      const change = await explainLastStep(checked).catch((error: unknown) => (error as Error).message);
      return { ...found, result, change };
    } catch (error) {
      return { ...found, error: (error as Error).message };
    }
  } catch (error) {
    return { error: (error as Error).message };
  }
}

const folder = process.argv[2];
if (!folder) throw new Error("Give the folder with the loan files.");
for (const name of readdirSync(folder).filter((file) => /\.(csv|xlsx|parquet)$/.test(file))) {
  const answer = await run(join(folder, name), name);
  writeFileSync(join(folder, name.replace(/\.\w+$/, ".browser.json")), JSON.stringify(answer));
}
