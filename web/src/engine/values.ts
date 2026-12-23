// Turn the text in a file into numbers, dates and days late.
// Each reader returns the value, or null when the cell is empty or cannot be read.
// A date is a whole number: the days since 1 January 1970.

const EMPTY = new Set([
  "", "-", "--", "n/a", "na", "#n/a", "null", "none", "nan", "nil", "?", ".",
]);
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const GROUPED = /^[+-]?(\d{1,3}(,\d{2,3})*,\d{3}|\d+)?(\.\d*)?([eE][+-]?\d+)?$/;
const MARKS = /^([+-]?)(?:[A-Za-z]{0,3}\p{Sc}|(?:[Rr][Ss]|[Kk][Rr]|[Ff][Rr])\.|[A-Za-z]{2,3}|R)([+-]?)/u;

/** The cell as trimmed text. Cells that only say "empty" become empty. */
export function cleanText(cell: string): string | null {
  const text = cell.replaceAll("\u00a0", " ").trim();
  return EMPTY.has(text.toLowerCase()) ? null : text;
}

/** Read a number such as "1,250.50", "(300)", "NGN 5 000" or "12.5%". */
export function readNumber(text: string, decimalMark = "."): number | null {
  const minus = /^\(.*\)$|-\s*$/.test(text);
  let body = text
    .replace(/[\s'\u2019\u202f()]/g, "")
    .replace(/-$/, "")
    .replace(MARKS, "$1$2")
    .replace(/(?:[A-Za-z]{3}|\p{Sc}|%)$/u, "");
  if (decimalMark === ",") {
    body = body.replaceAll(".", "\u0001").replaceAll(",", ".").replaceAll("\u0001", ",");
  }
  if (!GROUPED.test(body) || !/\d/.test(body)) return null;
  const value = Number(body.replaceAll(",", ""));
  if (Number.isNaN(value)) return null;
  return minus ? -Math.abs(value) : value;
}

export const dayNumber = (year: number, month: number, day: number): number =>
  Date.UTC(year, month - 1, day) / 864e5;

export const lastDay = (year: number, month: number): number => dayNumber(year, month + 1, 1) - 1;

export function dayParts(day: number): [number, number, number] {
  const date = new Date(day * 864e5);
  return [date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate()];
}

export const isoDate = (day: number): string => new Date(day * 864e5).toISOString().slice(0, 10);

const CLOCK = String.raw`(?:[ t]+\d{1,2}:\d{2}.*)?$`;
const NAME = `(${MONTHS.join("|")})[a-z]*`;
type Order = [year: number, month: number, day: number | null];
const pattern = (body: string): RegExp => new RegExp(body);

function dateStyles(dayFirst: boolean): [RegExp, Order][] {
  return [
    [pattern(String.raw`^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})` + CLOCK), [1, 2, 3]],
    [/^(\d{4})(\d{2})(\d{2})$/, [1, 2, 3]],
    [
      pattern(String.raw`^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})` + CLOCK),
      dayFirst ? [3, 2, 1] : [3, 1, 2],
    ],
    [pattern(String.raw`^(\d{1,2})[-/. ]*${NAME}[-/., ]*(\d{4}|\d{2})` + CLOCK), [3, 2, 1]],
    [pattern(String.raw`^${NAME} +(\d{1,2}),? +(\d{4})` + CLOCK), [3, 1, 2]],
    [/^(\d{4})[-/.](\d{1,2})$/, [1, 2, null]],
    [/^(\d{1,2})[-/.](\d{4})$/, [2, 1, null]],
    [pattern(String.raw`^${NAME}[-/., ]*(\d{4}|\d{2})$`), [2, 1, null]],
  ];
}
const DAY_FIRST = dateStyles(true);
const MONTH_FIRST = dateStyles(false);

/** Read a date in one of the common styles. A month with no day means its last day. */
export function readDate(cell: string, dayFirst = true): number | null {
  const text = cell.toLowerCase();
  for (const [style, [yearAt, monthAt, dayAt]] of dayFirst ? DAY_FIRST : MONTH_FIRST) {
    const found = style.exec(text);
    if (!found) continue;
    const yearText = found[yearAt] ?? "";
    const year = Number(yearText.length === 2 ? `20${yearText}` : yearText);
    const named = MONTHS.indexOf(found[monthAt] ?? "");
    const month = named >= 0 ? named + 1 : Number(found[monthAt]);
    if (month < 1 || month > 12 || year < 100) continue;
    if (dayAt === null) return lastDay(year, month);
    const day = Number(found[dayAt]);
    if (day < 1 || dayNumber(year, month, day) > lastDay(year, month)) continue;
    return dayNumber(year, month, day);
  }
  const serial = Number(/^(\d{5})(?:\.\d+)?$/.exec(text)?.[1]);
  return serial >= 20_000 && serial <= 80_000 ? serial - 25_569 : null;
}

/** Read days late from a number or a band. A band such as "31-60" gives its first day. */
export function readDaysLate(text: string, decimalMark = "."): number | null {
  // "Late (31-120 days)" says the same as "31-120 days".
  const low = text.toLowerCase().replace(/^(late|past due|overdue|delinquent)[\s:(]+/, "");
  const plain = readNumber(low.replace(/\s*(days?|dpd|months?|payments?)$/, ""), decimalMark);
  if (plain !== null) return plain;
  if (/^(current|on time|not late|up to date|performing)$/.test(low)) return 0;
  const first =
    /^(\d+)\s*(?:-|\u2013|to)\s*\d+\b/.exec(low) ?? /^(\d+)\s*\+/.exec(low) ?? /^>=\s*(\d+)/.exec(low);
  if (first) return Number(first[1]);
  const above = /^>\s*(\d+)/.exec(low);
  if (above) return Number(above[1]) + 1;
  return /^(<|(in )?grace period$)/.test(low) ? 1 : null;
}

/** Write a share as a percent. Halves go up, the same as in Python. */
export function percent(share: number, places = 0): string {
  const scale = 10 ** places;
  return `${(Math.floor(share * 100 * scale + 0.5) / scale).toFixed(places)}%`;
}

/** Write a number without decimals. Halves go up, the same as in Python. */
export const whole = (value: number): string => String(Math.floor(value + 0.5));
