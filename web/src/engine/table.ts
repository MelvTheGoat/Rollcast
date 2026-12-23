// A table of text cells. Each column keeps every different text once, and a code for each row.
// This keeps large files small in memory, and each text is read as a number or date only once.

export interface TextColumn {
  /** For each row, the place of its text in "words", or -1 for an empty cell. */
  codes: Int32Array;
  words: string[];
}

export interface Table {
  headers: string[];
  columns: TextColumn[];
  count: number;
  /** Row number in the file of the first row. */
  firstRow: number;
  separator: string | null;
}

/** The file cannot be read. The message says why in plain words. */
export class ReadError extends Error {
  override name = "ReadError";
}

export class ColumnBuilder {
  private codes = new Int32Array(1024);
  private places = new Map<string, number>();
  private words: string[] = [];
  length = 0;

  push(text: string | null): void {
    if (this.length === this.codes.length) {
      const larger = new Int32Array(this.codes.length * 2);
      larger.set(this.codes);
      this.codes = larger;
    }
    let code = -1;
    if (text !== null) {
      const known = this.places.get(text);
      if (known === undefined) {
        code = this.words.length;
        this.words.push(text);
        this.places.set(text, code);
      } else code = known;
    }
    this.codes[this.length++] = code;
  }

  /** Add empty cells until the column has this many rows. */
  fill(count: number): void {
    while (this.length < count) this.push(null);
  }

  build(from = 0): TextColumn {
    return { codes: this.codes.slice(from, this.length), words: this.words };
  }
}

export const LOOK_AHEAD = 50;

/** Find the row that holds the column names. Titles above the table are skipped. */
export function findHeader(rows: (string | null)[][]): number {
  const filled = rows.map((row) => row.filter((cell) => cell !== null).length);
  const widest = Math.max(0, ...filled);
  const found = rows.findIndex((row) => {
    const words = row.filter((cell) => cell !== null);
    return (
      words.length >= Math.max(1, 0.6 * widest) && !words.some((word) => /^[\d.,\-/: ]+$/.test(word))
    );
  });
  if (found < 0) throw new ReadError("No row with column names was found at the top of the file.");
  return found;
}

/** Give each column a name of its own. */
export function uniqueNames(cells: (string | null)[]): string[] {
  const names: string[] = [];
  cells.forEach((cell, i) => {
    const base = (cell || `Column ${i + 1}`).split(/\s+/).filter(Boolean).join(" ");
    let name = base;
    for (let copy = 2; names.includes(name) || name === "__row"; copy++) name = `${base} (${copy})`;
    names.push(name);
  });
  return names;
}
