// @vitest-environment node
import { describe, expect, test } from "vitest";
import { MappingError, guessMapping, loadMapping, personalColumns, saveMapping, simple } from "./mapping.ts";
import { readTable, type Table } from "./reader.ts";
import { SettingsError, mergeSettings, settingsProblems, defaultSettings, statusLabels } from "./settings.ts";

const read = (data: BlobPart, name = "a.csv"): Promise<Table> => readTable(new Blob([data]), name);
const cells = (table: Table): (string | null)[][] =>
  Array.from({ length: table.count }, (_, i) =>
    table.columns.map(({ codes, words }) => words[codes[i] ?? -1] ?? null),
  );

describe("reading a CSV file", () => {
  test("titles above the table are skipped", async () => {
    const table = await read("My loan book\n\nid,balance\nA,5\n");
    expect(table.headers).toEqual(["id", "balance"]);
    expect(table.firstRow).toBe(4);
    expect(cells(table)).toEqual([["A", "5"]]);
  });
  test.each([",", ";", "\t", "|"])("the separator %j is found", async (separator) => {
    const table = await read(["id", "note"].join(separator) + "\n" + ["A", '"x, ""y"";\nz"'].join(separator));
    expect(table.separator).toBe(separator);
    expect(cells(table)).toEqual([["A", 'x, "y";\nz']]);
  });
  test.each(["\n", "\r\n", "\r"])("the line end %j is read", async (lineEnd) => {
    expect(cells(await read(["id,balance", "A,5", "B,6"].join(lineEnd)))).toEqual([["A", "5"], ["B", "6"]]);
  });
  test("older Windows letters and UTF-16 are read", async () => {
    const wanted = [["Zoë", "5"]];
    const windows = Uint8Array.from("id,balance\nZoë,5\n", (letter) => letter.charCodeAt(0));
    expect(cells(await read(windows))).toEqual(wanted);
    const wide = new Uint16Array([0xfeff, ...Array.from("id,balance\nZoë,5\n", (l) => l.charCodeAt(0))]);
    expect(cells(await read(wide))).toEqual(wanted);
  });
  test("short rows get empty cells and long rows are cut", async () => {
    expect(cells(await read("a,b,c\n1\n1,2,3,4\n"))).toEqual([["1", null, null], ["1", "2", "3"]]);
  });
  test("a file read in many pieces gives the same rows", async () => {
    const rows = Array.from({ length: 60_000 }, (_, i) => `L${i},"a ""quoted"" cell\nof two lines",${i}`);
    const table = await read(`id,note,balance\n${rows.join("\n")}\n`);
    expect(table.count).toBe(60_000);
    expect(table.columns[1]?.words).toEqual(['a "quoted" cell\nof two lines']);
    expect(cells(table).at(-1)?.[2]).toBe("59999");
  });
  test("repeated and empty names get their own name", async () => {
    expect((await read("a,a,,b\nx,y,z,w\n")).headers).toEqual(["a", "a (2)", "Column 3", "b"]);
  });
  test.each([
    ["", "a.csv", "empty"],
    ["not excel", "a.xlsx", "damaged"],
    ["PK\x03\x04 broken", "a.xlsx", "damaged"],
    ["PAR1 broken", "a.parquet", "cannot be read"],
    ["\xd0\xcf\x11\xe0", "a.xls", "old or locked"],
    ["1,2\n3,4\n", "a.csv", "No row with column names"],
    ['id,note\nA,"open\n', "a.csv", "quote mark"],
    ["a\0b", "a.csv", "not a CSV"],
  ])("the unusable file %j gives a plain message", async (text, name, message) => {
    const data = Uint8Array.from(text, (letter) => letter.charCodeAt(0));
    await expect(read(data, name)).rejects.toThrow(message);
  });
});

describe("matching columns", () => {
  test("a saved mapping reads back the same", async () => {
    const { mapping } = guessMapping(await read("Loan ID,Balance\nA,5\n"));
    expect(loadMapping(saveMapping(mapping))).toEqual(mapping);
  });
  test.each(["{", "[]", '{"version":1,"columns":{"odd":"x"},"options":{}}'])("the mapping %s is refused", (text) => {
    expect(() => loadMapping(text)).toThrow(MappingError);
  });
  test("personal columns are listed but the age of a loan is not", () => {
    const headers = ["Borrower Name", "loan_age", "Email", "Balance"];
    expect(personalColumns(headers, new Set())).toEqual(["Borrower Name", "Email"]);
  });
  test("names are written in simple words", () => {
    expect(simple("currentBalance_USD")).toBe("current balance usd");
  });
});

describe("settings", () => {
  test.each(["month", "week"] as const)("the starting settings for a %s are good", (step) => {
    expect(settingsProblems(defaultSettings(step))).toEqual([]);
  });
  test.each([
    [{ steps: 0 }, "steps: must be 1 or more"],
    [{ late_bands: [30, 20, 90, 120] }, "must rise"],
    [{ default_days: 100 }, "above the last late band"],
    [{ typed_moves: [[1]] }, "typed_moves"],
    [{ provision: { stage_2_days: 30, stage_3_days: 20 } }, "above stage_2_days"],
  ])("%j is refused", (changes, message) => {
    expect(() => mergeSettings(changes)).toThrow(SettingsError);
    expect(() => mergeSettings(changes)).toThrow(message);
  });
  test("labels show the days", () => {
    expect(statusLabels(defaultSettings()).late_1).toBe("30 to 59 days late");
    expect(statusLabels(defaultSettings()).late_4).toBe("120 or more days late");
  });
});
