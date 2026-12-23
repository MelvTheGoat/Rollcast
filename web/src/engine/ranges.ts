// Turn the ups and downs of past months into a range around the forecast.
//
// Each path picks past months at random and lets the book move as it did in those months. The
// spread of many paths gives the range. It covers luck and the changes seen in the file. It does
// not cover an economy that the file has never seen.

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

/** How far the low and high ends are from the forecast, for each step. */
export class Range {
  private readonly low: Band;
  private readonly high: Band;
  private readonly middle: Band;

  constructor(low: Band, high: Band, middle: Band) {
    this.low = low;
    this.high = high;
    this.middle = middle;
  }

  /** The range around a forecast. The spread grows and shrinks with the forecast. */
  around(name: Measure, step: number, value: number): [number, number] {
    const middle = this.middle[name][step] ?? 0;
    const scale = name !== "net_loss" && middle > 0 ? value / middle : 1;
    let low = value + ((this.low[name][step] ?? 0) - middle) * scale;
    const high = value + ((this.high[name][step] ?? 0) - middle) * scale;
    if (name !== "net_loss") low = Math.max(0, low);
    return [Math.min(low, value), Math.max(high, value)];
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

/** Cash, recoveries, defaults and net loss at each step of one path. */
function runPath(pool: Pool, tables: Matrix[], payments: Matrix, curve: number[]): Band {
  const result: Band = { cash: [], recoveries: [], defaults: [], net_loss: [] };
  let { chance, balance } = pool;
  for (const table of tables) {
    let [paid, failed] = [0, 0];
    const nextChance = [0, 0, 0, 0, 0];
    const nextBalance = [0, 0, 0, 0, 0];
    for (let i = 0; i < OPEN; i++) {
      for (let j = 0; j <= PAID_OFF; j++) {
        const share = cell(table, i, j);
        const part = (chance[i] ?? 0) * share;
        const owed = (balance[i] ?? 0) * share;
        const interest = owed * pool.rate;
        if (j === PAID_OFF) {
          paid += owed + interest;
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
    result.cash.push(paid + back);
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

/** Build the range from the months in the file. Fewer than three moves give no range. */
export function pastRange(book: Book, moves: Moves, curve: number[], steps: number, share: number): Range | null {
  const months = moves.byStep.length;
  if (months < 3 || !book.count) return null;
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
  const each = (work: (values: number[]) => number): Band =>
    Object.fromEntries(
      MEASURES.map((name) => [
        name,
        Array.from({ length: steps }, (_, t) => work(paths.map((path) => path[name][t] ?? 0))),
      ]),
    ) as Band;
  return new Range(
    each((values) => quantile(values, tail)),
    each((values) => quantile(values, 1 - tail)),
    each((values) => sum(values) / values.length),
  );
}
