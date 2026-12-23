// Check a loan file and turn it into a clean book of loans.
// Every change is counted and listed with its row numbers. Nothing is changed in silence.
//
// Numbers and dates are kept in lists where NaN means "empty". Dates are days since 1970.

import { isWeekly, median, personalColumns, simple, type Mapping } from "./mapping.ts";
import {
  STEPS_IN_YEAR,
  defaultSettings,
  type Settings,
  type TimeStep,
} from "./settings.ts";
import { checkById, checks, columns, lenderWords, statuses } from "./spec.ts";
import type { Table, TextColumn } from "./table.ts";
import { cleanText, dayNumber, dayParts, isoDate, lastDay, readDate, readDaysLate, readNumber } from "./values.ts";

const PAYMENTS_IN_YEAR: Record<string, number> = {
  week: 365.25 / 7,
  two_weeks: 365.25 / 14,
  month: 12,
  quarter: 4,
};
const PAYMENT_DAYS: Record<string, number> = { week: 7, two_weeks: 14, month: 30, quarter: 90 };
const END_COLUMNS = ["end_date", "months_left", "weeks_left"];
const ROWS_SHOWN = 100;
const TOTAL_WORDS = new Set(["total", "totals", "grand total", "sum", "subtotal", "sub total"]);
const order = new Map(statuses.map((status, place) => [status.id, place]));
export const DEFAULT = order.get("default") ?? 5;
export const PAID_OFF = order.get("paid_off") ?? 6;

/** What one check found, in the shape of the result format. */
export interface Problem {
  check: string;
  level: string;
  column: string | null;
  count: number;
  rows: number[];
  balance: number;
  detail: string | null;
}

/** Clean loans, sorted by loan and date, with one row for each loan and step. */
export interface Loans {
  count: number;
  row: Int32Array;
  loan: Int32Array;
  ids: string[];
  /** 0 is the latest step, -1 the one before it. */
  period: Int32Array;
  date: Float64Array;
  status: Int8Array;
  /** Status in the next step, or -1 if it is not known. */
  next: Int8Array;
  numbers: Record<string, Float64Array>;
  texts: Record<string, TextColumn>;
}

export interface CheckedLoans {
  problems: Problem[];
  /** Empty if a problem stopped the work. */
  loans: Loans | null;
  settings: Settings;
  reportDate: string | null;
  snapshots: number;
  case: "some_history" | "no_history";
  /** Check the same file again with only the rows that were there on an earlier date. */
  asOf: (date: string) => CheckedLoans;
}

class StopError extends Error {}

export interface CheckOptions {
  settings?: Settings | null;
  reportDate?: string | null;
  dateOrderUnclear?: boolean;
}

/** Check every row of a file. Without settings, the time step is found from the dates. */
export function checkLoans(table: Table, mapping: Mapping, options: CheckOptions = {}): CheckedLoans {
  const work = new Work(table, mapping, options.settings ?? null, options.reportDate ?? null);
  if (options.dateOrderUnclear) work.note("date_order_unclear", 1);
  let loans: Loans | null = null;
  try {
    loans = work.run();
  } catch (error) {
    if (!(error instanceof StopError)) throw error;
  }
  const settings = work.settings ?? defaultSettings();
  return {
    problems: work.sortedProblems(),
    loans,
    settings,
    reportDate: loans && work.reportDate !== null ? isoDate(work.reportDate) : null,
    snapshots: loans ? work.snapshots : 0,
    case: loans && work.snapshots >= 3 ? "some_history" : "no_history",
    asOf: (date) =>
      checkLoans(table, mapping, { settings: { ...settings, report_date: null }, reportDate: date }),
  };
}

type Test = (i: number) => boolean;
const NONE = Number.NaN;
const has = (value: number | undefined): boolean => !Number.isNaN(value);
const at = (list: ArrayLike<number>, i: number): number => list[i] ?? NONE;
/** Round up, but let a tiny error from earlier arithmetic pass. */
const roundUp = (value: number): number => Math.ceil(Math.round(value * 1e6) / 1e6);

function parseDay(text: string | null | undefined): number | null {
  return text ? readDate(text) : null;
}

class Work {
  private readonly table: Table;
  private readonly mapping: Mapping;
  settings: Settings | null;
  reportDate: number | null;
  snapshots = 0;
  private problems: Problem[] = [];

  private count = 0;
  private row = new Int32Array(0);
  private loan = new Int32Array(0);
  private ids: string[] = [];
  private period = new Int32Array(0);
  /** "default", "paid_off" and "open" as 2, 1 and 0. -1 is not known. */
  private mark = new Int8Array(0);
  private numbers: Record<string, Float64Array> = {};
  private texts: Record<string, TextColumn> = {};

  constructor(table: Table, mapping: Mapping, settings: Settings | null, reportDate: string | null) {
    this.table = table;
    this.mapping = mapping;
    this.settings = settings;
    this.reportDate = parseDay(reportDate) ?? parseDay(settings?.report_date);
  }

  run(): Loans {
    this.readValues();
    this.dropUnusableRows();
    this.setTimeSteps();
    this.fixAmounts();
    this.fixDates();
    this.fixTerms();
    const status = this.setStatus();
    const next = this.lookAtHistory(status);
    return {
      count: this.count,
      row: this.row,
      loan: this.loan,
      ids: this.ids,
      period: this.period,
      date: this.num("snapshot_date"),
      status,
      next,
      numbers: this.numbers,
      texts: this.texts,
    };
  }

  private num(name: string): Float64Array {
    const list = this.numbers[name];
    if (!list) throw new Error(`there is no column ${name}`);
    return list;
  }

  // Reporting

  note(check: string, count: number, column: string | null = null, detail: string | null = null): void {
    const level = checkById.get(check)?.level ?? "note";
    this.problems.push({ check, level, column, count, rows: [], balance: 0, detail });
  }

  private stop(check: string, column: string | null = null, detail: string | null = null): never {
    this.note(check, 1, column, detail);
    throw new StopError();
  }

  /** Note the rows a check found and the money owed in them, each loan counted once. */
  private report(check: string, where: Test, column: string | null = null): boolean {
    let count = 0;
    let nameless = 0;
    let latest: Int32Array | null = null;
    const rows: number[] = [];
    const balance = this.num("balance");
    const day = this.num("snapshot_date");
    for (let i = 0; i < this.count; i++) {
      if (!where(i)) continue;
      count++;
      rows.push(at(this.row, i));
      const loan = at(this.loan, i);
      if (loan < 0) {
        nameless += Math.max(0, at(balance, i) || 0);
        continue;
      }
      latest ??= new Int32Array(this.ids.length).fill(-1);
      const other = at(latest, loan);
      if (other < 0 || this.isLater(day, i, other)) latest[loan] = i;
    }
    if (!count) return false;
    let owed = nameless;
    for (const i of latest ?? []) if (i >= 0) owed += Math.max(0, at(balance, i) || 0);
    const shown = Int32Array.from(rows).sort().slice(0, ROWS_SHOWN);
    this.note(check, count, column);
    Object.assign(this.problems.at(-1) ?? {}, { rows: [...shown], balance: owed });
    return true;
  }

  private isLater(day: Float64Array, i: number, other: number): boolean {
    const [a, b] = [at(day, i), at(day, other)];
    if (a === b || (!has(a) && !has(b))) return at(this.row, i) > at(this.row, other);
    return !has(b) || a > b;
  }

  private leaveOut(check: string, where: Test, column: string | null = null): void {
    if (!this.report(check, where, column)) return;
    const keep: number[] = [];
    for (let i = 0; i < this.count; i++) if (!where(i)) keep.push(i);
    this.take(keep);
  }

  /** Keep these rows, in this order. */
  private take(places: ArrayLike<number>): void {
    const size = places.length;
    const pick = <T extends Int32Array | Int8Array | Float64Array>(list: T, into: T): T => {
      for (let i = 0; i < size; i++) into[i] = list[places[i] ?? 0] ?? 0;
      return into;
    };
    this.row = pick(this.row, new Int32Array(size));
    this.loan = pick(this.loan, new Int32Array(size));
    if (this.period.length) this.period = pick(this.period, new Int32Array(size));
    if (this.mark.length) this.mark = pick(this.mark, new Int8Array(size));
    for (const [name, list] of Object.entries(this.numbers)) {
      this.numbers[name] = pick(list, new Float64Array(size));
    }
    for (const [name, { codes, words }] of Object.entries(this.texts)) {
      this.texts[name] = { codes: pick(codes, new Int32Array(size)), words };
    }
    this.count = size;
  }

  private change(check: string, column: string, where: Test, value: number | ((i: number) => number)): void {
    const hit: number[] = [];
    for (let i = 0; i < this.count; i++) if (where(i)) hit.push(i);
    if (!hit.length) return;
    this.report(check, where, column);
    const list = this.num(column);
    const changed = hit.map((i) => (typeof value === "number" ? value : value(i)));
    hit.forEach((i, k) => {
      list[i] = changed[k] ?? NONE;
    });
  }

  sortedProblems(): Problem[] {
    const place = new Map(checks.map((check, i) => [check.id, i]));
    const compare = (a: string | null, b: string | null): number =>
      (a ?? "") < (b ?? "") ? -1 : (a ?? "") > (b ?? "") ? 1 : 0;
    return this.problems.toSorted(
      (a, b) =>
        (place.get(a.check) ?? 0) - (place.get(b.check) ?? 0) ||
        compare(a.column, b.column) ||
        compare(a.detail, b.detail),
    );
  }

  // Step by step

  private readValues(): void {
    const { table, mapping } = this;
    const used = mapping.columns;
    for (const name of personalColumns(table.headers, new Set(Object.values(used)))) {
      this.note("personal_data", 1, null, name);
    }
    if (!table.count) this.stop("no_rows");
    for (const [id, header] of Object.entries(used)) {
      if (!table.headers.includes(header)) this.note("missing_column", 1, id, header);
    }
    for (const { id, need } of columns) if (need === "needed" && !(id in used)) this.note("missing_column", 1, id);
    if (!END_COLUMNS.some((id) => id in used)) this.note("missing_column", 1, "end_date");
    if (this.problems.some((p) => p.check === "missing_column")) throw new StopError();

    // Clean the texts, and keep only rows where some used column is filled.
    const cleaned = new Map<string, TextColumn>();
    for (const [id, header] of Object.entries(used)) {
      const column = table.columns[table.headers.indexOf(header)];
      if (column) cleaned.set(id, clean(column));
    }
    const filled: number[] = [];
    const lists = [...cleaned.values()].map((column) => column.codes);
    for (let i = 0; i < table.count; i++) if (lists.some((codes) => at(codes, i) >= 0)) filled.push(i);
    if (!filled.length) this.stop("no_rows");

    this.count = filled.length;
    this.row = Int32Array.from(filled, (i) => table.firstRow + i);
    const mark = mapping.options.decimal_mark;
    const dayFirst = mapping.options.date_order === "day_first";
    const bad: [string, Uint8Array][] = [];
    for (const { id, kind } of columns) {
      const source = cleaned.get(id);
      const codes = Int32Array.from(filled, (i) => (source ? at(source.codes, i) : -1));
      const words = source?.words ?? [];
      if (kind === "text") {
        this.texts[id] = { codes, words };
        continue;
      }
      const read = Float64Array.from(words, (text) => {
        const value =
          kind === "date" ? readDate(text, dayFirst) : kind === "days" ? readDaysLate(text, mark) : readNumber(text, mark);
        return value ?? NONE;
      });
      this.numbers[id] = Float64Array.from(codes, (code) => (code < 0 ? NONE : at(read, code)));
      // In a column that also holds the status, words without days are nothing odd.
      const isStatus = kind === "days" && used[id] === used.lender_status;
      if (!isStatus && read.some((value) => !has(value))) {
        bad.push([id, Uint8Array.from(codes, (code) => (code >= 0 && !has(at(read, code)) ? 1 : 0))]);
      }
    }
    // Give loans a number in the order of their names.
    const names = this.texts.loan_id ?? { codes: new Int32Array(this.count).fill(-1), words: [] };
    const sorted = names.words.map((word, code) => ({ word, code }));
    sorted.sort((a, b) => (a.word < b.word ? -1 : a.word > b.word ? 1 : 0));
    const rank = new Int32Array(names.words.length);
    sorted.forEach(({ code }, i) => {
      rank[code] = i;
    });
    this.ids = sorted.map(({ word }) => word);
    this.loan = names.codes.map((code) => (code < 0 ? -1 : at(rank, code)));
    delete this.texts.loan_id;
    for (const { id } of columns) {
      const found = bad.find(([name]) => name === id)?.[1];
      if (found) this.report("unreadable_value", (i) => found[i] === 1, id);
    }
  }

  private dropUnusableRows(): void {
    const { options } = this.mapping;
    const isTotal = this.ids.map((id) => TOTAL_WORDS.has(id.toLowerCase().replace(/^[ :]+|[ :]+$/g, "")));
    const total = (i: number): boolean => isTotal[at(this.loan, i)] ?? false;
    let named = 0;
    this.num("balance").forEach((value, i) => {
      // A row with no loan ID is not known to be a total, so it is not in this sum.
      if (at(this.loan, i) >= 0 && !total(i) && has(value)) named += value;
    });
    const near = 0.0001 * Math.max(1, Math.abs(named));
    this.leaveOut("total_row", (i) => {
      const balance = at(this.num("balance"), i);
      return total(i) || (at(this.loan, i) < 0 && balance > 0 && Math.abs(balance - named) < near);
    });
    this.leaveOut("missing_loan_id", (i) => at(this.loan, i) < 0, "loan_id");
    if ("snapshot_date" in this.mapping.columns) {
      this.leaveOut("missing_snapshot_date", (i) => !has(at(this.num("snapshot_date"), i)), "snapshot_date");
    } else if (this.reportDate === null) {
      this.stop("no_snapshot_date", "snapshot_date");
    } else this.num("snapshot_date").fill(this.reportDate);
    const last = this.reportDate;
    if (last !== null) {
      this.leaveOut("after_report_date", (i) => at(this.num("snapshot_date"), i) > last, "snapshot_date");
    }
    const { codes, words } = this.texts.currency ?? { codes: new Int32Array(0), words: [] };
    const currencies = [...new Set([...new Set(codes)].filter((c) => c >= 0).map((c) => words[c]?.toUpperCase() ?? ""))];
    if (currencies.length > 1) {
      this.stop("mixed_currency", "currency", currencies.sort().slice(0, 5).join(", "));
    }

    this.understandStatus();
    const balance = this.num("balance");
    const chargedOff = this.num("charged_off_amount");
    for (let i = 0; i < this.count; i++) {
      if (!has(at(balance, i)) && (at(this.mark, i) > 0 || at(chargedOff, i) > 0)) balance[i] = 0;
    }
    for (const id of ["balance", "interest_rate"]) {
      if (this.count && !this.num(id).some(has)) this.note("empty_column", 1, id);
    }
    if (this.count && options.empty_days_late === "leave_out") {
      this.leaveOut("missing_days_late", (i) => !has(at(this.num("days_late"), i)) && at(this.mark, i) <= 0, "days_late");
    }
    if (this.problems.some((p) => p.level === "stop")) throw new StopError();
    this.leaveOut("missing_balance", (i) => !has(at(this.num("balance"), i)), "balance");
    this.dropCopies();
    if (!this.count) this.stop("nothing_left");
  }

  /** Leave out second rows for the same loan and day. */
  private dropCopies(): void {
    const day = this.num("snapshot_date");
    const first = new Map<string, number>();
    const kind = new Uint8Array(this.count);
    const lists = [...Object.values(this.numbers), ...Object.values(this.texts).map((t) => t.codes), this.mark];
    for (let i = 0; i < this.count; i++) {
      const key = `${at(this.loan, i)} ${at(day, i)}`;
      const other = first.get(key);
      if (other === undefined) first.set(key, i);
      else kind[i] = lists.every((list) => Object.is(list[i], list[other])) ? 2 : 1;
    }
    this.report("duplicate_different", (i) => kind[i] === 1, "loan_id");
    this.report("duplicate_same", (i) => kind[i] === 2, "loan_id");
    if (kind.some(Boolean)) {
      const keep: number[] = [];
      kind.forEach((value, i) => {
        if (!value) keep.push(i);
      });
      this.take(keep);
    }
  }

  /** Turn the lender's own words into default, paid_off, open or nothing. */
  private understandStatus(): void {
    const known = new Map(Object.entries(lenderWords).flatMap(([mark, group]) => group.map((word) => [word, mark])));
    const { codes, words } = this.texts.lender_status ?? { codes: new Int32Array(0), words: [] };
    const meaning = words.map((text) => {
      const name = simple(text);
      let mark = known.get(name);
      if (mark === undefined) {
        let longest = "";
        for (const word of known.keys()) {
          if (word.includes(" ") && ` ${name} `.includes(` ${word} `) && word.length > longest.length) longest = word;
        }
        mark = known.get(longest);
      }
      return mark === undefined ? -1 : mark === "default" ? 2 : mark === "paid_off" ? 1 : 0;
    });
    this.mark = Int8Array.from(codes, (code) => (code < 0 ? -1 : (meaning[code] ?? -1)));
    this.report("unknown_status", (i) => at(codes, i) >= 0 && at(this.mark, i) < 0, "lender_status");
  }

  private setTimeSteps(): void {
    const day = this.num("snapshot_date");
    const dates = new Set(day);
    this.settings ??= defaultSettings(isWeekly(dates) ? "week" : "month");
    const last = Math.max(...dates);
    const step = this.settings.time_step;
    const [lastYear, lastMonth] = dayParts(last);
    const periodOf = new Map(
      [...dates].map((date) => {
        const [year, month] = dayParts(date);
        return [date, step === "month" ? (year - lastYear) * 12 + month - lastMonth : -Math.round((last - date) / 7)];
      }),
    );
    this.period = Int32Array.from(day, (date) => periodOf.get(date) ?? 0);

    // Sort by loan and step. Then keep the last day of each step.
    const place = Int32Array.from({ length: this.count }, (_, i) => i);
    place.sort((a, b) => at(this.loan, a) - at(this.loan, b) || at(day, a) - at(day, b) || a - b);
    this.take(place);
    const isExtra = Uint8Array.from({ length: this.count }, (_, i) =>
      at(this.loan, i + 1) === at(this.loan, i) && at(this.period, i + 1) === at(this.period, i) ? 1 : 0,
    );
    this.leaveOut("extra_snapshot", (i) => isExtra[i] === 1, "snapshot_date");
    const periods = this.allPeriods();
    this.snapshots = periods.length;
    const holes = (periods.at(-1) ?? 0) - (periods[0] ?? 0) + 1 - periods.length;
    if (holes) this.note("missing_snapshot", holes, "snapshot_date");
    this.reportDate ??= last;
  }

  private allPeriods(): number[] {
    return [...new Set(this.period)].sort((a, b) => a - b);
  }

  private fixAmounts(): void {
    const balance = this.num("balance");
    this.change("negative_balance", "balance", (i) => at(balance, i) < 0, 0);
    this.change("paid_off_with_balance", "balance", (i) => at(this.mark, i) === 1 && at(balance, i) > 0, 0);
    const days = this.num("days_late");
    this.change("missing_days_late", "days_late", (i) => !has(at(days, i)) && at(balance, i) > 0 && at(this.mark, i) <= 0, 0);
    this.change("negative_days_late", "days_late", (i) => at(days, i) < 0, 0);
    const { days_late_unit: unit, payment_every: every } = this.mapping.options;
    const scale = unit === "payments" ? (PAYMENT_DAYS[every] ?? 30) : 1;
    for (let i = 0; i < this.count; i++) days[i] = Math.floor((at(days, i) || 0) * scale);
    const score = this.num("credit_score");
    this.change("score_out_of_range", "credit_score", (i) => at(score, i) <= 0 || at(score, i) > 1000, NONE);
    for (const id of ["original_amount", "collateral_value"]) {
      const list = this.num(id);
      for (let i = 0; i < this.count; i++) if (!(at(list, i) > 0)) list[i] = NONE;
    }
    const original = this.num("original_amount");
    this.report("balance_above_original", (i) => at(balance, i) > 1.5 * at(original, i), "balance");
  }

  private fixDates(): void {
    const [start, end, day] = [this.num("start_date"), this.num("end_date"), this.num("snapshot_date")];
    const monthOf = remember((date) => {
      const [year, month] = dayParts(date);
      return year * 12 + month;
    });
    const monthEnd = remember((date) => {
      const [year, month] = dayParts(date);
      return lastDay(year, month);
    });
    // A snapshot may be dated at the start of the month, so the same month is fine.
    this.change("start_after_snapshot", "start_date", (i) => monthOf(at(start, i)) > monthOf(at(day, i)), NONE);
    this.change("end_before_start", "start_date", (i) => at(end, i) < at(start, i), NONE);
    const days = this.num("days_late");
    this.report("late_longer_than_age", (i) => at(days, i) > monthEnd(at(day, i)) - at(start, i), "days_late");
  }

  /** Set the rate for a year, the payment for a step and the steps left. */
  private fixTerms(): void {
    const step: TimeStep = this.settings?.time_step ?? "month";
    const aYear = STEPS_IN_YEAR[step];
    const { rate_unit, rate_period, payment_every } = this.mapping.options;
    const balance = this.num("balance");
    const owed = (i: number): boolean => at(balance, i) > 0;
    const sameLoan = (i: number): boolean => i > 0 && at(this.loan, i) === at(this.loan, i - 1);

    const rate = this.num("interest_rate");
    const scale =
      (rate_unit === "percent" ? 0.01 : 1) * (rate_period === "year" ? 1 : STEPS_IN_YEAR[rate_period as TimeStep]);
    for (let i = 0; i < this.count; i++) rate[i] = at(rate, i) * scale;
    this.change("rate_out_of_range", "interest_rate", (i) => at(rate, i) < 0 || at(rate, i) > 10, NONE);
    if (!rate.some(has)) this.stop("empty_column", "interest_rate");
    const missing = rate.map((value) => (has(value) ? 0 : 1));
    if (missing.some(Boolean)) {
      this.report("missing_rate", (i) => missing[i] === 1 && owed(i), "interest_rate");
      // A loan's own earlier row is the best source. Later rows would be from the future.
      for (let i = 0; i < this.count; i++) if (missing[i] && sameLoan(i)) rate[i] = at(rate, i - 1);
      const product = this.texts.product_type?.codes ?? new Int32Array(this.count).fill(-1);
      const groups = new Map<number, number[]>();
      rate.forEach((value, i) => {
        if (!has(value)) return;
        const group = groups.get(at(product, i));
        if (group) group.push(value);
        else groups.set(at(product, i), [value]);
      });
      const middles = new Map([...groups].map(([code, rates]) => [code, median(rates)]));
      const middle = median([...rate].filter(has)) ?? 0;
      for (let i = 0; i < this.count; i++) if (!has(at(rate, i))) rate[i] = middles.get(at(product, i)) ?? middle;
    }

    const left = this.stepsToEnd(step, aYear);
    const payment = this.num("scheduled_payment");
    const perStep = (PAYMENTS_IN_YEAR[payment_every] ?? 12) / aYear;
    const noPayment = new Uint8Array(this.count);
    for (let i = 0; i < this.count; i++) {
      payment[i] = at(payment, i) > 0 ? at(payment, i) * perStep : NONE;
      if (!has(at(payment, i))) noPayment[i] = 1;
    }
    const ownEnd = new Float64Array(this.count).fill(NONE);
    let lastPayment = NONE;
    for (let i = 0; i < this.count; i++) {
      if (!sameLoan(i)) lastPayment = NONE;
      ownEnd[i] = has(at(left, i)) ? at(left, i) + at(this.period, i) : sameLoan(i) ? at(ownEnd, i - 1) : NONE;
      if (!noPayment[i]) lastPayment = at(payment, i);
      else if (owed(i)) payment[i] = lastPayment;
    }
    const interest = (i: number): number => (at(balance, i) * at(rate, i)) / aYear;
    const byPayment = (i: number): number => {
      const each = at(rate, i) / aYear;
      const pay = at(payment, i);
      if (!owed(i) || !(pay > interest(i))) return NONE;
      return roundUp(each === 0 ? at(balance, i) / pay : -Math.log(1 - interest(i) / pay) / Math.log(1 + each));
    };
    this.change("past_end", "steps_left", (i) => at(left, i) <= 0 && owed(i), (i) => byPayment(i) || 1);
    const noEnd = left.map((value, i) => (!has(value) && owed(i) ? 1 : 0));
    this.report("missing_end", (i) => noEnd[i] === 1, "end_date");
    const known: number[] = [];
    for (let i = 0; i < this.count; i++) {
      if (noEnd[i]) {
        left[i] = has(at(ownEnd, i)) ? Math.max(1, at(ownEnd, i) - at(this.period, i)) : byPayment(i);
      }
      // Closed loans have no time left and must not pull the middle value down.
      if (!owed(i)) left[i] = 0;
      else if (has(at(left, i))) known.push(at(left, i));
    }
    const middle = Math.ceil(median(known) ?? NONE);
    for (let i = 0; i < this.count; i++) if (!has(at(left, i))) left[i] = middle;
    if (left.some((value) => !has(value))) this.stop("empty_column", "end_date");
    this.report("missing_payment", (i) => noPayment[i] === 1 && owed(i), "scheduled_payment");
    for (let i = 0; i < this.count; i++) {
      if (has(at(payment, i))) continue;
      const each = at(rate, i) / aYear;
      const byTerm =
        each === 0 ? at(balance, i) / at(left, i) : interest(i) / (1 - (1 + each) ** -at(left, i));
      payment[i] = owed(i) ? byTerm : 0;
    }
    this.report("payment_below_interest", (i) => owed(i) && at(payment, i) <= interest(i), "scheduled_payment");
  }

  /** Steps from each snapshot to the end of the loan, as given in the file. */
  private stepsToEnd(step: TimeStep, aYear: number): Float64Array {
    const [end, day] = [this.num("end_date"), this.num("snapshot_date")];
    const [months, weeks] = [this.num("months_left"), this.num("weeks_left")];
    const parts = new Map<number, [number, number, number]>();
    const partsOf = (date: number): [number, number, number] => {
      let found = parts.get(date);
      if (!found) parts.set(date, (found = dayParts(date)));
      return found;
    };
    const left = new Float64Array(this.count);
    for (let i = 0; i < this.count; i++) {
      let value = NONE;
      if (has(at(end, i))) {
        if (step === "month") {
          const [endYear, endMonth, endDay] = partsOf(at(end, i));
          const [year, month, today] = partsOf(at(day, i));
          const laterDay = endDay > today && dayNumber(year, month + 1, 1) - 1 !== at(day, i);
          value = (endYear - year) * 12 + endMonth - month + (laterDay ? 1 : 0);
        } else value = Math.ceil((at(end, i) - at(day, i)) / 7);
      } else if (has(at(months, i))) value = (at(months, i) * aYear) / 12;
      else if (has(at(weeks, i))) value = (at(weeks, i) * aYear) / STEPS_IN_YEAR.week;
      left[i] = roundUp(value);
    }
    this.numbers.steps_left = left;
    return left;
  }

  /** Give each row one status. After a default, a loan stays in default. */
  private setStatus(): Int8Array {
    const settings = this.settings ?? defaultSettings();
    const [balance, days, lost] = [this.num("balance"), this.num("days_late"), this.num("charged_off_amount")];
    const status = new Int8Array(this.count);
    let failed = false;
    for (let i = 0; i < this.count; i++) {
      if (at(this.loan, i) !== at(this.loan, i - 1)) failed = false;
      const isOwed = at(balance, i) > 0;
      failed ||= at(this.mark, i) === 2 || at(lost, i) > 0 || (at(days, i) >= settings.default_days && isOwed);
      if (failed) status[i] = DEFAULT;
      else if (!isOwed) status[i] = PAID_OFF;
      else status[i] = settings.late_bands.filter((start) => at(days, i) >= start).length;
    }
    return status;
  }

  /** Compare each row with the loan's row before it and after it. Return the next status. */
  private lookAtHistory(status: Int8Array): Int8Array {
    const settings = this.settings ?? defaultSettings();
    const [balance, days, lost] = [this.num("balance"), this.num("days_late"), this.num("charged_off_amount")];
    const sameAsBefore = (i: number): boolean => i > 0 && at(this.loan, i) === at(this.loan, i - 1);
    const given = lost.slice();
    this.change(
      "repeated_charge_off",
      "charged_off_amount",
      (i) => at(given, i) > 0 && sameAsBefore(i) && at(given, i) === at(given, i - 1),
      0,
    );
    this.report(
      "balance_jump",
      (i) => sameAsBefore(i) && at(balance, i - 1) > 0 && at(balance, i) > 1.1 * at(balance, i - 1),
      "balance",
    );
    const periods = this.allPeriods();
    const following = new Map(periods.map((period, i) => [period, periods[i + 1]]));
    // 1 if a loan is no longer in the file, 2 if it was also very late.
    const gone = new Uint8Array(this.count);
    const next = new Int8Array(this.count).fill(-1);
    for (let i = 0; i < this.count; i++) {
      const period = at(this.period, i);
      const nextSeen = following.get(period);
      if (at(this.loan, i + 1) === at(this.loan, i)) {
        if (at(this.period, i + 1) === period + 1) next[i] = at(status, i + 1);
      } else if (nextSeen !== undefined && at(status, i) < DEFAULT) {
        gone[i] = at(days, i) >= settings.gone_default_days ? 2 : 1;
        if (nextSeen === period + 1) next[i] = gone[i] === 2 ? DEFAULT : PAID_OFF;
      }
    }
    this.report("gone_as_default", (i) => gone[i] === 2);
    this.report("gone_as_paid", (i) => gone[i] === 1);
    return next;
  }
}

/** Clean each different text of a column once. */
function clean(column: TextColumn): TextColumn {
  const words: string[] = [];
  const places = new Map<string, number>();
  const renamed = Int32Array.from(column.words, (word) => {
    const text = cleanText(word);
    if (text === null) return -1;
    let place = places.get(text);
    if (place === undefined) {
      place = words.push(text) - 1;
      places.set(text, place);
    }
    return place;
  });
  return { codes: column.codes.map((code) => (code < 0 ? -1 : at(renamed, code))), words };
}

/** Remember the answer for each date, since a file has few different dates. */
function remember(work: (date: number) => number): (date: number) => number {
  const known = new Map<number, number>();
  return (date) => {
    if (!has(date)) return NONE;
    let answer = known.get(date);
    if (answer === undefined) known.set(date, (answer = work(date)));
    return answer;
  };
}
