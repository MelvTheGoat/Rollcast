// @vitest-environment node
import { expect, test } from "vitest";
import { writeXlsx } from "../export/xlsx.ts";
import { Zip } from "./zip.ts";

test("a file that unpacks to too much is stopped before it fills the memory", async () => {
  const rows = Array.from({ length: 2000 }, () => ["the same text again and again"]);
  const zip = await Zip.open(await writeXlsx([{ name: "Loans", columns: [{ width: 10 }], rows }]));
  const name = "xl/worksheets/sheet1.xml";
  const read = async (most?: number): Promise<number> => {
    let length = 0;
    for await (const piece of zip.pieces(name, most)) length += piece.length;
    return length;
  };
  const whole = await read();
  expect(whole).toBeGreaterThan(100_000);
  expect(await read(whole)).toBe(whole);
  await expect(read(whole - 1)).rejects.toThrow("too large");
});
