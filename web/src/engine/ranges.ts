// Put a likely range around the forecast. It adds up three reasons to be wrong: months differ,
// loans are few, and forecasts of this kind are usually off by some share. The Python module
// ranges.py says more.

import { DEFAULT, OPEN, PAID_OFF, cell, matrix, sum, type Matrix, type Moves } from "./moves.ts";
import type { Book } from "./project.ts";
import { engine } from "./spec.ts";

export const MEASURES = ["cash", "recoveries", "defaults", "net_loss"] as const;
export type Measure = (typeof MEASURES)[number];
type Band = Record<Measure, number[]>;

/** The mulberry32 generator. It gives the same numbers in Python and in the browser. */
export function randomNumbers(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** The usual error as a share. It grows from the first step until it stays the same. */
function usualError(name: Measure, step: number, aYear: number): number {
  const [first = 0, later = 0] = engine.range_usual_error[name];
  const grows = (engine.range_grows_months * aYear) / 12 - 1;
  return first + (later - first) * Math.min(1, step / grows);
}

/** How many standard deviations hold this share of a bell curve. Good to three digits. */
export function normalLimit(share: number): number {
  const t = Math.sqrt(-2 * Math.log((1 - share) / 2));
  const top = 2.515517 + t * (0.802853 + t * 0.010328);
  return t - top / (1 + t * (1.432788 + t * (0.189269 + t * 0.001308)));
}

/** The usual error holds this share of the results. */
const MEASURED_AT = 0.8;

export class Range {
  private readonly share: number;
  private readonly aYear: number;
  private readonly low: Band;
  private readonly high: Band;
  private readonly middle: Band;
  private readonly paidOff: number[];
  /** The balance of the loan that a random unit of money belongs to. */
  private readonly loan: number;

  constructor(share: number, aYear: number, low: Band, high: Band, middle: Band, paidOff: number[], loan: number) {
    this.share = share;
    this.aYear = aYear;
    this.low = low;
    this.high = high;
    this.middle = middle;
    this.paidOff = paidOff;
    this.loan = loan;
  }

  /** The low and high end for one forecast. "values" are all forecasts of the step. */
  around(name: Measure, step: number, values: Record<Measure, number>): [number, number] {
    const [value, middle] = [values[name], this.middle[name][step] ?? 0];
    const scale = name !== "net_loss" && middle > 0 ? value / middle : 1;
    // Money that moves with whole loans, not as a small part of each one.
    const lumps = {
      cash: (this.paidOff[step] ?? 0) * scale + values.recoveries,
      recoveries: values.recoveries,
      defaults: values.defaults,
      net_loss: values.defaults + values.recoveries,
    }[name];
    const limit = normalLimit(this.share);
    const luck = limit * Math.sqrt(Math.max(lumps, 0) * this.loan);
    const level = name === "net_loss" ? values.defaults : value;
    const usual = (limit / normalLimit(MEASURED_AT)) * usualError(name, step, this.aYear) * level;
    const below = (middle - (this.low[name][step] ?? 0)) * scale;
    const above = ((this.high[name][step] ?? 0) - middle) * scale;
    const low = value - Math.hypot(below, luck, usual);
    return [name === "net_loss" ? low : Math.max(0, low), value + Math.hypot(above, luck, usual)];
  }
}

/** The whole book, treated as one big loan. */
interface Pool {
  chance: number[];
  balance: number[];
  rate: number;
  payment: number;
}

function poolOf(book: Book): Pool {
  const chance = [0, 0, 0, 0, 0];
  const balance = [0, 0, 0, 0, 0];
  let interest = 0;
  for (let i = 0; i < book.count; i++) {
    const [status, owed] = [book.status[i] ?? 0, book.balance[i] ?? 0];
    chance[status] = (chance[status] ?? 0) + 1;
    balance[status] = (balance[status] ?? 0) + owed;
    interest += owed * (book.rate[i] ?? 0);
  }
  const owed = sum(balance);
  return { chance, balance, rate: owed ? interest / owed : 0, payment: sum(book.payment) / Math.max(1, book.count) };
}

type Path = Band & { paidOff: number[] };

/** Cash, recoveries, defaults, net loss and what is paid off early at each step of one path. */
function runPath(pool: Pool, tables: Matrix[], payments: Matrix, curve: number[]): Path {
  const result: Path = { cash: [], recoveries: [], defaults: [], net_loss: [], paidOff: [] };
  let { chance, balance } = pool;
  for (const table of tables) {
    let [paid, failed, whole] = [0, 0, 0];
    const nextChance = [0, 0, 0, 0, 0];
    const nextBalance = [0, 0, 0, 0, 0];
    for (let i = 0; i < OPEN; i++) {
      for (let j = 0; j <= PAID_OFF; j++) {
        const share = cell(table, i, j);
        const part = (chance[i] ?? 0) * share;
        const owed = (balance[i] ?? 0) * share;
        const interest = owed * pool.rate;
        if (j === PAID_OFF) {
          whole += owed + interest;
          continue;
        }
        const count = cell(payments, i, j);
        const got = Math.min(count * pool.payment * part, owed + interest);
        const left = owed - Math.min(Math.max(got - count * interest, 0), owed);
        paid += got;
        if (j === DEFAULT) failed += left;
        else {
          nextChance[j] = (nextChance[j] ?? 0) + part;
          nextBalance[j] = (nextBalance[j] ?? 0) + left;
        }
      }
    }
    const step = result.defaults.push(failed) - 1;
    let back = 0;
    for (let age = 0; age <= step && age < curve.length; age++) {
      back += (result.defaults[step - age] ?? 0) * (curve[age] ?? 0);
    }
    result.recoveries.push(back);
    result.cash.push(paid + whole + back);
    result.paidOff.push(whole);
    result.net_loss.push(failed - back);
    [chance, balance] = [nextChance, nextBalance];
  }
  return result;
}

/** The value that a share of the list is below, on a straight line between neighbours. */
export function quantile(values: number[], share: number): number {
  const sorted = values.toSorted((a, b) => a - b);
  const place = share * (sorted.length - 1);
  const low = Math.floor(place);
  const from = sorted[low] ?? 0;
  return from + ((sorted[Math.min(low + 1, sorted.length - 1)] ?? 0) - from) * (place - low);
}

/** Build the range from the months in the file. Without two moves there is no range. */
export function pastRange(book: Book, moves: Moves, curve: number[], steps: number, share: number, aYear: number): Range | null {
  const months = moves.byStep.length;
  if (months < 2 || !book.count) return null;
  const tables = moves.byStep.map((counts) =>
    matrix(OPEN, 7, (i, j) => (cell(counts, i, j) + cell(moves.chance, i, j)) / (sum(counts[i] ?? []) + 1)),
  );
  const pool = poolOf(book);
  const random = randomNumbers(1);
  const paths = Array.from({ length: engine.range_paths }, () => {
    const picks = Array.from({ length: steps }, () => tables[Math.floor(random() * months)] ?? []);
    return runPath(pool, picks, moves.payments, curve);
  });
  const tail = (1 - share) / 2;
  const average = (values: number[]): number => sum(values) / values.length;
  const each = (work: (values: number[]) => number): Band =>
    Object.fromEntries(
      MEASURES.map((name) => [
        name,
        Array.from({ length: steps }, (_, t) => work(paths.map((path) => path[name][t] ?? 0))),
      ]),
    ) as Band;
  const owed = sum(pool.balance);
  return new Range(
    share,
    aYear,
    each((values) => Math.min(quantile(values, tail), average(values))),
    each((values) => Math.max(quantile(values, 1 - tail), average(values))),
    each(average),
    Array.from({ length: steps }, (_, t) => average(paths.map((path) => path.paidOff[t] ?? 0))),
    owed ? book.balance.reduce((total, value) => total + value * value, 0) / owed : 0,
  );
}
