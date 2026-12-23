// @vitest-environment node
import { expect, test } from "vitest";
import type { Result } from "../engine/forecast.ts";
import { readTable } from "../engine/reader.ts";
import type { Table } from "../engine/table.ts";
import { Tool } from "../tool.ts";
import { csvCell } from "./files.ts";
import { columnName, writeXlsx } from "./xlsx.ts";

const textAt = ({ columns }: Table, column: number, row: number): string | undefined =>
  columns[column]?.words[columns[column].codes[row] ?? -1];

/** A book with seven months, a quote and a formula in the loan names, and one default. */
function book(): File {
  const rows = ["Loan ID,Snapshot Date,Balance,Days Late,Interest Rate,Monthly Payment,Months Left"];
  for (let loan = 1; loan <= 30; loan++) {
    const id = loan === 8 ? "=1+1" : loan === 9 ? "'a <b> & c'" : `L${loan}`;
    for (let month = 1; month <= 7; month++) {
      const late = loan % 8 === 0 ? 30 * Math.max(0, month - (loan === 16 ? 0 : 4)) : 0;
      rows.push(`${id},2026-0${month}-28,${5000 - month * 90},${late},9.5,150,${60 - month}`);
    }
  }
  return new File([rows.join("\n")], "book.csv");
}

async function forecast(style: "ifrs9" | "cecl"): Promise<{ tool: Tool; result: Result }> {
  const tool = new Tool();
  const { mapping } = await tool.open(book());
  const { settings } = tool.check(mapping, null, null);
  return { tool, result: await tool.forecast({ ...settings, provision: { ...settings.provision, style } }) };
}

/** The rows of a CSV without quotes inside. */
const rowsOf = async (file: Blob): Promise<string[][]> =>
  (await file.text()).trim().split("\r\n").map((line) => line.split(","));

test("columns are named as in a spreadsheet", () => {
  expect([0, 25, 26, 701, 702].map(columnName)).toEqual(["A", "Z", "AA", "ZZ", "AAA"]);
});

test("a written workbook can be read again", async () => {
  const file = await writeXlsx([
    { name: "One & two", columns: [{ width: 10 }, { width: 10, style: "money" }, { width: 12 }], rows: [["Name", "Amount", "Day"], ['a <b> & "c"', 12.5, { day: "2026-02-28" }], ["d", { formula: "B2*2", value: 25 }, null]] },
  ]);
  const table = await readTable(file, "made.xlsx");
  expect(table.headers).toEqual(["Name", "Amount", "Day"]);
  expect([textAt(table, 0, 0), textAt(table, 1, 0), textAt(table, 1, 1)]).toEqual(['a <b> & "c"', "12.5", "25"]);
  expect(textAt(table, 2, 0)).toContain("2026-02-28");
});

test.each(["ifrs9", "cecl"] as const)("the loans add up to the provision, %s", async (style) => {
  const { tool, result } = await forecast(style);
  const [, ...loans] = await rowsOf(await tool.download("loans"));
  const total = loans.reduce((sum, row) => sum + Number(row.at(-1)), 0);
  expect(total).toBeCloseTo(result.provision.total, 6);
  expect(loans.length).toBe(result.provision.groups.reduce((sum, group) => sum + group.loans, 0));
  expect((await tool.download("workbook")).size).toBeGreaterThan(5000);
});

test("a loan name that looks like a formula cannot run in a spreadsheet", async () => {
  const { tool } = await forecast("ifrs9");
  const text = await (await tool.download("loans")).text();
  expect(text).toContain("\r\n'=1+1,");
  expect(text).not.toContain("\r\n=1+1");
});

test("only a real negative number may start with a minus in a CSV file", () => {
  expect(["-5", "-0.5", "-.5", "A-1"].map(csvCell)).toEqual(["-5", "-0.5", "-.5", "A-1"]);
  const harmful = ["-2+3+cmd|' /C calc'!A0", "-1-A1", "+1", "@SUM(A1)", "\t=1", "\n=1"];
  for (const text of harmful) expect(csvCell(text).replace(/^"/, "").startsWith("'"), text).toBe(true);
});

test("a change of scenario keeps the test on the past, and a change of bands checks the file again", async () => {
  const { tool, result } = await forecast("ifrs9");
  const { settings } = result;
  const worse = await tool.forecast({ ...settings, scenarios: settings.scenarios.map((one) => ({ ...one, unemployment_change: 6 })) });
  expect(worse.backtest).toEqual(result.backtest);
  expect(worse.provision.total).toBeGreaterThan(result.provision.total);
  const bands = await tool.forecast({ ...settings, late_bands: [15, 45, 75, 105] });
  expect(bands.settings.late_bands).toEqual([15, 45, 75, 105]);
  // The same settings give the same answer again.
  expect(await tool.forecast(settings)).toEqual(result);
});
