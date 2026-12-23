// Read an Excel file (.xlsx). The largest sheet is taken as the loan file.

import { ColumnBuilder, LOOK_AHEAD, ReadError, findHeader, uniqueNames, type Table } from "./table.ts";
import { Zip } from "./zip.ts";

const NAMED: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };

function plain(text: string): string {
  if (!text.includes("&") && !text.includes("_x")) return text;
  return text
    .replace(/_x([0-9A-Fa-f]{4})_/g, (_, code: string) => String.fromCharCode(parseInt(code, 16)))
    .replace(/&(#x?[0-9A-Fa-f]+|\w+);/g, (whole, name: string) => {
      if (name.startsWith("#x")) return String.fromCodePoint(parseInt(name.slice(2), 16));
      if (name.startsWith("#")) return String.fromCodePoint(Number(name.slice(1)));
      return NAMED[name] ?? whole;
    });
}

const attribute = (tag: string, name: string): string | null =>
  plain(new RegExp(`(?:^|\\s)${name}\\s*=\\s*"([^"]*)"`).exec(tag)?.[1] ?? "") || null;

/** The text of all <t> parts, without the small reading aids used in Japanese files. */
function textOf(body: string): string {
  const main = body.includes("rPh") ? body.replace(/<(?:\w+:)?rPh\b[\s\S]*?<\/(?:\w+:)?rPh>/g, "") : body;
  let text = "";
  for (const part of main.matchAll(/<(?:\w+:)?t(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?t>/g)) {
    text += plain(part[1] ?? "");
  }
  return text;
}

/** For each cell style, true if it shows a number as a date. */
function dateStyles(styles: string): boolean[] {
  const custom = new Map<string, string>();
  for (const [tag] of styles.matchAll(/<(?:\w+:)?numFmt\s[^>]*>/g)) {
    custom.set(attribute(tag, "numFmtId") ?? "", attribute(tag, "formatCode") ?? "");
  }
  const cells = /<(?:\w+:)?cellXfs\b[^>]*>([\s\S]*?)<\/(?:\w+:)?cellXfs>/.exec(styles)?.[1] ?? "";
  return [...cells.matchAll(/<(?:\w+:)?xf\s[^>]*>/g)].map(([tag]) => {
    const id = attribute(tag, "numFmtId") ?? "0";
    const code = custom.get(id);
    if (code === undefined) {
      const known = Number(id);
      return (known >= 14 && known <= 22) || (known >= 27 && known <= 36) || (known >= 45 && known <= 58);
    }
    const bare = code.replace(/"[^"]*"|\\.|\[(?!h|m|s)[^\]]*\]|_./gi, "");
    return /[dmyhs]/i.test(bare) && !/general/i.test(bare);
  });
}

function excelDate(serial: number, from1904: boolean): string | null {
  const days = Math.floor(serial) + (from1904 ? 1462 : 0);
  const time = new Date((days - 25569) * 864e5);
  return Number.isNaN(time.getTime()) ? null : time.toISOString().slice(0, 10);
}

function columnNumber(place: string): number {
  let number = 0;
  for (const letter of place) {
    const code = letter.charCodeAt(0);
    if (code < 65 || code > 90) break;
    number = number * 26 + code - 64;
  }
  return number - 1;
}

/** Cells of one sheet, filled row by row. */
class Sheet {
  readonly builders: ColumnBuilder[] = [];
  height = 0;

  set(row: number, column: number, text: string): void {
    if (column < 0 || column > 16_383) return;
    while (this.builders.length <= column) this.builders.push(new ColumnBuilder());
    const builder = this.builders[column];
    if (!builder) return;
    builder.fill(row);
    if (builder.length === row) builder.push(text);
    this.height = Math.max(this.height, row + 1);
  }
}

export async function readExcel(source: Blob): Promise<Table> {
  const zip = await Zip.open(source);
  const book = await zip.text("xl/workbook.xml");
  if (!book) {
    throw new ReadError("This Excel type cannot be read here. Save the file as .xlsx or CSV.");
  }
  const from1904 = /date1904\s*=\s*"(?:1|true)"/.test(book);
  const shared: string[] = [];
  let rest = "";
  for await (const piece of zip.pieces("xl/sharedStrings.xml")) {
    rest = eachPart(rest + piece, "si", (_, body) => void shared.push(textOf(body)));
  }
  const isDate = dateStyles(await zip.text("xl/styles.xml"));

  let best: Sheet | null = null;
  for (const name of await sheetFiles(zip, book)) {
    const sheet = new Sheet();
    let row = -1;
    let left = "";
    for await (const piece of zip.pieces(name)) {
      left = eachPart(left + piece, "row", (tag, body) => {
        const given = attribute(tag, "r");
        row = given ? Number(given) - 1 : row + 1;
        readRow(sheet, row, body, shared, isDate, from1904);
      });
    }
    const size = sheet.height * sheet.builders.length;
    if (size && (!best || size > best.height * best.builders.length)) best = sheet;
  }
  if (!best) throw new ReadError("The Excel file has no filled sheet.");
  return toTable(best);
}

async function sheetFiles(zip: Zip, book: string): Promise<string[]> {
  const targets = new Map<string, string>();
  for (const [tag] of (await zip.text("xl/_rels/workbook.xml.rels")).matchAll(/<(?:\w+:)?Relationship\s[^>]*>/g)) {
    targets.set(attribute(tag, "Id") ?? "", attribute(tag, "Target") ?? "");
  }
  const files: string[] = [];
  for (const [tag] of book.matchAll(/<(?:\w+:)?sheet\s[^>]*>/g)) {
    const target = targets.get(attribute(tag, "r:id") ?? /\w+:id="([^"]*)"/.exec(tag)?.[1] ?? "");
    if (target) files.push(target.startsWith("/") ? target.slice(1) : `xl/${target}`);
  }
  return files;
}

/** Call back for each whole part such as <row>…</row>. Return the text that is left over. */
function eachPart(text: string, name: string, found: (tag: string, body: string) => void): string {
  const pattern = new RegExp(`<(?:\\w+:)?${name}(\\s[^>]*?)?(?:/>|>([\\s\\S]*?)</(?:\\w+:)?${name}>)`, "g");
  let end = 0;
  for (let part = pattern.exec(text); part; part = pattern.exec(text)) {
    found(part[1] ?? "", part[2] ?? "");
    end = pattern.lastIndex;
  }
  return text.slice(end);
}

const CELL = /<(?:\w+:)?c(\s[^>]*?)?(?:\/>|>([\s\S]*?)<\/(?:\w+:)?c>)/g;

function readRow(
  sheet: Sheet,
  row: number,
  body: string,
  shared: string[],
  isDate: boolean[],
  from1904: boolean,
): void {
  let column = -1;
  for (const [, tag = "", inner = ""] of body.matchAll(CELL)) {
    const place = attribute(tag, "r");
    column = place ? columnNumber(place) : column + 1;
    const type = attribute(tag, "t") ?? "n";
    const value = /<(?:\w+:)?v(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?v>/.exec(inner)?.[1];
    let text: string | null;
    if (type === "inlineStr") text = textOf(inner);
    else if (value === undefined || type === "e") text = null;
    else if (type === "s") text = shared[Number(value)] ?? null;
    else if (type === "b") text = value === "1" ? "true" : "false";
    else if (type === "n") {
      const amount = Number(value);
      text = isDate[Number(attribute(tag, "s") ?? 0)] ? excelDate(amount, from1904) : String(amount);
    } else text = plain(value);
    if (text !== null) sheet.set(row, column, text);
  }
}

function toTable(sheet: Sheet): Table {
  const { builders, height } = sheet;
  for (const builder of builders) builder.fill(height);
  const all = builders.map((builder) => builder.build());
  const top = Array.from({ length: Math.min(LOOK_AHEAD, height) }, (_, row) =>
    all.map((column) => column.words[column.codes[row] ?? -1] ?? null),
  );
  const header = findHeader(top);
  return {
    headers: uniqueNames(top[header] ?? []),
    columns: all.map(({ codes, words }) => ({ codes: codes.slice(header + 1), words })),
    count: height - header - 1,
    firstRow: header + 2,
    separator: null,
  };
}
