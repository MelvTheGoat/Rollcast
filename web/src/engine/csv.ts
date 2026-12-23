// Read a CSV file piece by piece, so a large file does not have to fit in one text.

import { ColumnBuilder, LOOK_AHEAD, ReadError, findHeader, uniqueNames, type Table } from "./table.ts";

const SEPARATORS = [",", ";", "\t", "|"];
const TOP = 1_000_000;
const LONGEST_ROW = 4_000_000;

/** Read rows from pieces of text. Cells may be in quotes and may hold line breaks. */
export class CsvReader {
  private rest = "";
  private readonly separator: string;
  private readonly onRow: (cells: string[]) => void;
  private readonly lineEnd: string;

  constructor(separator: string, onRow: (cells: string[]) => void, lineEnd = "\n") {
    this.separator = separator;
    this.onRow = onRow;
    this.lineEnd = lineEnd;
  }

  push(piece: string, isLast = false): void {
    const text = this.rest + piece;
    let at = 0;
    while (at < text.length) {
      const next = this.row(text, at, isLast);
      if (next < 0) break;
      at = next;
    }
    this.rest = text.slice(at);
    if (this.rest.length > LONGEST_ROW) throw quoteError();
  }

  /** Read one row that starts at a place. Return where the next one starts, or -1 to wait. */
  private row(text: string, start: number, isLast: boolean): number {
    const { separator, lineEnd } = this;
    const cells: string[] = [];
    let at = start;
    for (;;) {
      let cell = "";
      let from = at;
      if (text[at] === '"') {
        from = at + 1;
        for (;;) {
          const quote = text.indexOf('"', from);
          if (quote < 0) {
            if (isLast) throw quoteError();
            return -1;
          }
          cell += text.slice(from, quote);
          from = quote + 1;
          if (text[from] !== '"') break;
          cell += '"';
          from++;
        }
      }
      let end = from;
      while (end < text.length && text[end] !== separator && text[end] !== lineEnd) end++;
      if (end >= text.length && !isLast) return -1;
      const closes = end >= text.length || text[end] === lineEnd;
      const tail = closes && text[end - 1] === "\r" && end > from ? end - 1 : end;
      cells.push(cell + text.slice(from, tail));
      at = end + 1;
      if (closes) break;
    }
    this.onRow(cells);
    return at;
  }
}

const quoteError = (): ReadError =>
  new ReadError("The CSV file cannot be read. A quote mark may be missing.");

/** Split a short text into rows. Broken quotes at the end are ignored. */
export function rowsOf(text: string, separator: string): string[][] {
  const rows: string[][] = [];
  const reader = new CsvReader(separator, (cells) => rows.push(cells));
  try {
    reader.push(text, true);
  } catch {
    // The text was cut in the middle of a quoted cell.
  }
  return rows.map((row) => (row.length === 1 && row[0] === "" ? [] : row));
}

/** Pick the separator that gives the most lines with the same number of cells. */
export function findSeparator(lines: string[]): string {
  let best = SEPARATORS[0] ?? ",";
  let bestScore = [-1, -1];
  for (const separator of SEPARATORS) {
    const widths = new Map<number, number>();
    for (const row of rowsOf(lines.join("\n"), separator)) {
      if (row.length > 1) widths.set(row.length, (widths.get(row.length) ?? 0) + 1);
    }
    let score = [0, 0];
    for (const [width, count] of widths) if (isMore([count, width], score)) score = [count, width];
    if (isMore(score, bestScore)) [best, bestScore] = [separator, score];
  }
  return best;
}

const isMore = (a: number[], b: number[]): boolean =>
  (a[0] ?? 0) > (b[0] ?? 0) || (a[0] === b[0] && (a[1] ?? 0) > (b[1] ?? 0));

async function* pieces(source: Blob, encoding: string): AsyncGenerator<string> {
  const decoder = new TextDecoder(encoding, { fatal: encoding === "utf-8" });
  const reader = source.stream().getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    yield decoder.decode(value, { stream: true });
  }
  yield decoder.decode();
}

export async function readCsv(source: Blob, onProgress?: (share: number) => void): Promise<Table> {
  const start = new Uint8Array(await source.slice(0, 2).arrayBuffer());
  if (start[0] === 0xff && start[1] === 0xfe) return readAs(source, "utf-16le", onProgress);
  if (start[0] === 0xfe && start[1] === 0xff) return readAs(source, "utf-16be", onProgress);
  try {
    return await readAs(source, "utf-8", onProgress);
  } catch (error) {
    // The file has letters in the older Windows style.
    if (error instanceof TypeError) return readAs(source, "windows-1252", onProgress);
    throw error;
  }
}

async function readAs(
  source: Blob,
  encoding: string,
  onProgress?: (share: number) => void,
): Promise<Table> {
  let top: string | null = "";
  let done = 0;
  let table: { reader: CsvReader; finish: () => Table } | null = null;
  for await (const piece of pieces(source, encoding)) {
    if (top !== null) {
      top += piece;
      if (top.length < TOP) continue;
      table = begin(top);
      top = null;
    } else table?.reader.push(piece);
    done += piece.length;
    onProgress?.(Math.min(1, done / source.size));
  }
  table ??= begin(top ?? "");
  table.reader.push("", true);
  return table.finish();
}

/** Look at the top of the file to find the separator and the names, then set up the columns. */
function begin(top: string): { reader: CsvReader; finish: () => Table } {
  if (top.slice(0, 10_000).includes("\0")) {
    throw new ReadError("The file is not a CSV, Excel or Parquet file.");
  }
  const lines = top.split(/\r\n|\n|\r/, LOOK_AHEAD * 2);
  const separator = findSeparator(lines);
  const rows = rowsOf(lines.join("\n"), separator)
    .slice(0, LOOK_AHEAD)
    .map((row) => row.map((cell) => cell.trim() || null));
  const header = findHeader(rows);
  const headers = uniqueNames(rows[header] ?? []);
  const lineEnd = top.includes("\n") ? "\n" : "\r";
  let from = 0;
  for (let i = 0; i < header; i++) from = top.indexOf(lineEnd, from) + 1;

  const builders = headers.map(() => new ColumnBuilder());
  let isHeader = true;
  const reader = new CsvReader(
    separator,
    (cells) => {
      if (isHeader) {
        isHeader = false;
        return;
      }
      builders.forEach((builder, i) => {
        builder.push(cells[i] || null);
      });
    },
    lineEnd,
  );
  reader.push(top.slice(from));
  const finish = (): Table => ({
    headers,
    columns: builders.map((builder) => builder.build()),
    count: builders[0]?.length ?? 0,
    firstRow: header + 2,
    separator,
  });
  return { reader, finish };
}
