// Match the columns of a file to the columns Rollcast needs.
// The guess uses the column names and a look at the values. The user can fix it and save it.

import { columnById, columns, personalHeaders, personalWords, schemaProblems, shortWords, type Column } from "./spec.ts";
import type { Table, TextColumn } from "./table.ts";
import { cleanText, readDate, readDaysLate, readNumber } from "./values.ts";

export interface Options {
  date_order: string;
  decimal_mark: string;
  rate_unit: string;
  rate_period: string;
  days_late_unit: string;
  payment_every: string;
  empty_days_late: string;
}

export interface Mapping {
  columns: Record<string, string>;
  options: Options;
}

export interface Guess {
  mapping: Mapping;
  /** The columns whose names matched word for word. */
  sure: Set<string>;
  dateOrderUnclear: boolean;
}

export const DEFAULT_OPTIONS: Options = {
  date_order: "day_first",
  decimal_mark: ".",
  rate_unit: "percent",
  rate_period: "year",
  days_late_unit: "days",
  payment_every: "month",
  empty_days_late: "on_time",
};
const SAMPLE_ROWS = 20_000;

/** The mapping file breaks a rule. The message lists each problem. */
export class MappingError extends Error {
  override name = "MappingError";
}

export const saveMapping = (mapping: Mapping): string =>
  `${JSON.stringify({ version: 1, ...mapping }, null, 2)}\n`;

/** Read a saved mapping and check it. */
export function loadMapping(text: string): Mapping {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    throw new MappingError("This is not a mapping file. It should be a JSON file saved from this page.");
  }
  const problems = schemaProblems("mapping", data);
  if (problems.length) throw new MappingError(problems.join("\n"));
  const { columns: matched, options } = data as Mapping;
  return { columns: matched, options };
}

/**
 * Write a column name in lower case words: "currentBalance_USD" is "current balance usd".
 * Accents are left out, so "Währung" is "wahrung".
 */
export function simple(name: string): string {
  return name
    .replaceAll("ß", "ss")
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/(?<=[a-z0-9])(?=[A-Z])/g, " ")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

/** The same words with short forms written out: "Mos. Left" is "months left". */
export const fullName = (header: string): string =>
  simple(header)
    .split(" ")
    .map((word) => shortWords.get(word) ?? word)
    .join(" ");

/** How well a file column name fits a Rollcast column, from 0 to 100. */
export function nameScore(header: string, column: Column): number {
  if (header === simple(column.id) || column.names.includes(header)) return 100;
  const words = header.split(" ").filter(Boolean);
  if (words.some((word) => column.not_words.includes(word))) return 0;
  let best = 0;
  for (const name of column.names) {
    const wanted = name.split(" ");
    // One short word such as "id" is too weak inside a longer name.
    if (wanted.every((word) => words.includes(word)) && (wanted.length > 1 || name.length > 3)) {
      best = Math.max(best, 50 + Math.floor((40 * wanted.length) / words.length));
    }
  }
  return best;
}

/** File columns that look like personal data and are not matched to anything. */
export function personalColumns(headers: string[], used: Set<string>): string[] {
  return headers.filter((header) => {
    const name = simple(header);
    const inside = personalWords.some((word) => ` ${name} `.includes(` ${word} `));
    return !used.has(header) && (inside || personalHeaders.includes(name));
  });
}

/** The cleaned texts in a sample of rows, each with the number of times it is there. */
type Texts = Map<string, number>;

function sampleTexts(column: TextColumn): Texts {
  const counts = new Map<number, number>();
  for (const code of column.codes.subarray(0, SAMPLE_ROWS)) {
    if (code >= 0) counts.set(code, (counts.get(code) ?? 0) + 1);
  }
  const texts: Texts = new Map();
  for (const [code, count] of counts) {
    const text = cleanText(column.words[code] ?? "");
    if (text !== null) texts.set(text, (texts.get(text) ?? 0) + count);
  }
  return texts;
}

function countWhere(texts: Texts, test: (text: string) => boolean): number {
  let total = 0;
  for (const [text, count] of texts) if (test(text)) total += count;
  return total;
}

/** Guess the mapping from the names and the values. */
export function guessMapping(table: Table): Guess {
  const texts = new Map(
    table.headers.map((header, i) => {
      const column = table.columns[i];
      return [header, column ? sampleTexts(column) : new Map<string, number>()];
    }),
  );
  const of = (header: string | undefined): Texts => texts.get(header ?? "") ?? new Map<string, number>();
  const decimalMark = guessDecimalMark([...texts.values()], table.separator);

  const scored: { score: number; order: number; place: number; header: string; id: string }[] = [];
  table.headers.forEach((header, place) => {
    columns.forEach((column, order) => {
      let score = nameScore(fullName(header), column);
      if (!score) return;
      // Keep an exact name as a last choice, so the checks can show the bad values.
      if (!valuesFit(of(header), column.kind, decimalMark)) score = score === 100 ? 1 : 0;
      if (score) scored.push({ score, order, place, header, id: column.id });
    });
  });
  scored.sort((a, b) => b.score - a.score || a.order - b.order || a.place - b.place);
  const found = new Map<string, string>();
  const taken = new Set<string>();
  const sure = new Set<string>();
  for (const { score, header, id } of scored) {
    if (found.has(id) || taken.has(header)) continue;
    found.set(id, header);
    taken.add(header);
    if (score === 100) sure.add(id);
  }
  const matched: Record<string, string> = {};
  for (const { id } of columns) {
    const header = found.get(id);
    if (header !== undefined) matched[id] = header;
  }

  if (matched.days_late === undefined && matched.lender_status !== undefined) {
    // Some files say how late a loan is only in words, such as "30-59 days past due".
    if (tellsDays(of(matched.lender_status), decimalMark)) matched.days_late = matched.lender_status;
  }

  const dates = Object.entries(matched)
    .filter(([id]) => columnById.get(id)?.kind === "date")
    .map(([, header]) => of(header));
  const dateOrder = guessDateOrder(dates);
  const options: Options = {
    ...DEFAULT_OPTIONS,
    decimal_mark: decimalMark,
    date_order: dateOrder ?? "day_first",
  };
  if (matched.interest_rate) {
    Object.assign(options, guessRate(fullName(matched.interest_rate), of(matched.interest_rate), decimalMark));
  }
  if (/\b(months|payments|instalments|installments)\b/.test(fullName(matched.days_late ?? ""))) {
    options.days_late_unit = "payments";
  }
  if (matched.scheduled_payment) {
    const name = fullName(matched.scheduled_payment);
    const weekly = matched.snapshot_date !== undefined && areWeekly(of(matched.snapshot_date), dateOrder);
    if (name.includes("week") || (weekly && !name.includes("month"))) options.payment_every = "week";
  }
  const dateOrderUnclear =
    dateOrder === null &&
    dates.some((d) => countWhere(d, (text) => /^\d{1,2}[-/. ]\d{1,2}[-/. ]\d{2,4}/.test(text)) > 0);
  return { mapping: { columns: matched, options }, sure, dateOrderUnclear };
}

/** True if most values can be read as the kind of the column. An empty column fits. */
function valuesFit(texts: Texts, kind: string, decimalMark: string): boolean {
  if (kind === "text" || !texts.size) return true;
  let good = 0;
  for (const text of texts.keys()) {
    const value =
      kind === "date"
        ? (readDate(text, true) ?? readDate(text, false))
        : kind === "days"
          ? readDaysLate(text, decimalMark)
          : readNumber(text, decimalMark);
    // A rate above 100% is money, such as the German "Rate" for a payment.
    if (value !== null && (kind !== "percent" || Math.abs(value) <= 100)) good++;
  }
  return good / texts.size >= 0.5;
}

/** True if a column of words has a number of days in it and most of it can be read as days. */
const tellsDays = (texts: Texts, decimalMark: string): boolean =>
  [...texts.keys()].some((text) => /\d/.test(text)) && valuesFit(texts, "days", decimalMark);

/** Count values that can only be read one way, such as "1.234,56" or "12.5". */
function guessDecimalMark(all: Texts[], separator: string | null): string {
  let comma = 0;
  let point = 0;
  for (const texts of all) {
    for (const [text, count] of texts) {
      if (!/^[^\d]{0,5}[\d.,\s'\u00a0]+[^\d]{0,4}$/.test(text)) continue;
      const body = text.replace(/[^\d.,]/g, "");
      if (/^[\d.]*,(\d{1,2}|\d{4,})$/.test(body)) comma += count;
      const dated = /^\d{1,4}\.\d{1,2}\.\d{1,4}$/.test(body);
      if (!dated && /^[\d,]*\.(\d{1,2}|\d{4,})$/.test(body)) point += count;
    }
  }
  if (comma === point) return separator === ";" ? "," : ".";
  return comma > point ? "," : ".";
}

/** Look for a day above 12. Return nothing if the dates could be read both ways. */
function guessDateOrder(all: Texts[]): string | null {
  let dayFirst = 0;
  let monthFirst = 0;
  for (const texts of all) {
    for (const text of texts.keys()) {
      const parts = /^(\d{1,2})[-/. ](\d{1,2})[-/. ]\d{2,4}/.exec(text);
      if (Number(parts?.[1]) > 12) dayFirst++;
      if (Number(parts?.[2]) > 12) monthFirst++;
    }
  }
  if (dayFirst === monthFirst) return null;
  return dayFirst > monthFirst ? "day_first" : "month_first";
}

export function median(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = Float64Array.from(values).sort();
  const half = sorted.length >> 1;
  const high = sorted[half] ?? 0;
  return sorted.length % 2 ? high : ((sorted[half - 1] ?? 0) + high) / 2;
}

/** True if the usual gap between snapshots is about a week. */
export function isWeekly(days: Iterable<number>): boolean {
  const sorted = [...new Set(days)].sort((a, b) => a - b);
  const gap = median(sorted.slice(1).map((day, i) => day - (sorted[i] ?? 0)));
  return gap !== null && gap >= 5 && gap <= 10;
}

function areWeekly(texts: Texts, dateOrder: string | null): boolean {
  const days = [...texts.keys()].map((text) => readDate(text, dateOrder !== "month_first"));
  return isWeekly(days.filter((day) => day !== null));
}

/** A typical rate below 1 with no percent sign must be a fraction. */
function guessRate(header: string, texts: Texts, decimalMark: string): Partial<Options> {
  const rates: number[] = [];
  let marked = false;
  for (const [text, count] of texts) {
    if (text.includes("%")) marked = true;
    const rate = readNumber(text, decimalMark);
    if (rate !== null && rate > 0) for (let i = 0; i < count; i++) rates.push(rate);
  }
  const middle = median(rates);
  const found: Partial<Options> = {
    rate_unit: middle !== null && middle < 1 && !marked ? "fraction" : "percent",
  };
  if (/\b(month|monthly|pm|monatlich|mensuel|mensual|mensal|mensile|maand)\b/.test(header)) found.rate_period = "month";
  else if (/\b(week|weekly|pw)\b/.test(header)) found.rate_period = "week";
  return found;
}
