// Learn from history how loans move between statuses, and how much they pay as they move.
// A table of moves has one row for each open status and one column for each status after a step.

import type { Loans } from "./loans.ts";
import { STEPS_IN_YEAR, type Settings } from "./settings.ts";
import { engine } from "./spec.ts";

export type Matrix = number[][];
export const OPEN = 5;
export const DEFAULT = 5;
export const PAID_OFF = 6;
const STEP_DAYS = { month: 30, week: 7 };

export interface Moves {
  /** 5 by 7: the chance of each move. */
  chance: Matrix;
  /** 5 by 6: payments that arrive with each move, as a share of the scheduled payment. */
  payments: Matrix;
  seen: Matrix;
  /** Moves counted in the file from each open status. */
  counted: number[];
  ownWeight: number;
  weights: number[];
  byStep: Matrix[];
}

export const zeros = (rows: number, columns: number): Matrix =>
  Array.from({ length: rows }, () => new Array<number>(columns).fill(0));
export const sum = (values: Iterable<number>): number => {
  let total = 0;
  for (const value of values) total += value;
  return total;
};
export const cell = (table: Matrix, i: number, j: number): number => table[i]?.[j] ?? 0;
export const add = (table: Matrix, i: number, j: number, value: number): void => {
  const row = table[i];
  if (row) row[j] = (row[j] ?? 0) + value;
};
/** Make a table by working out each cell. */
export const matrix = (rows: number, columns: number, work: (i: number, j: number) => number): Matrix =>
  Array.from({ length: rows }, (_, i) => Array.from({ length: columns }, (_, j) => work(i, j)));

const at = (list: ArrayLike<number> | undefined, i: number): number => list?.[i] ?? Number.NaN;

/** The moves of one step as a flat list. */
export interface StepMoves {
  size: number;
  from: Int32Array;
  to: Int32Array;
  chance: Float64Array;
}

/** The moves of each loan at each step of a forecast. The first step has the number 0. */
export interface Moving {
  steps: number;
  /** The list is only good until the next call. */
  at: (step: number, loan: number) => StepMoves;
}

/** One table of moves as a flat list, without the moves that never happen. */
function stepMoves(chance: Matrix): StepMoves {
  const list = chance.flatMap((row, i) => row.flatMap((value, j) => (value ? [[i, j, value] as const] : [])));
  return {
    size: list.length,
    from: Int32Array.from(list, (move) => move[0]),
    to: Int32Array.from(list, (move) => move[1]),
    chance: Float64Array.from(list, (move) => move[2]),
  };
}

/** Every loan follows the same table in each step. A table that is used twice is made once. */
export function sameForAll(tables: Matrix[]): Moving {
  const made = new Map<Matrix, StepMoves>();
  const steps = tables.map((table) => {
    let moves = made.get(table);
    if (!moves) made.set(table, (moves = stepMoves(table)));
    return moves;
  });
  return { steps: steps.length, at: (step) => steps[step] as StepMoves };
}

/** Count the moves in the history and mix them with a starting table. */
export function learnMoves(loans: Loans, settings: Settings, builtInPayments: Matrix | null = null): Moves {
  const aYear = STEPS_IN_YEAR[settings.time_step];
  const { balance, interest_rate: rate, scheduled_payment: payment, steps_left: left } = loans.numbers;
  const seen = zeros(7, 7);
  const counts = zeros(OPEN, 7);
  const byPeriod = new Map<number, Matrix>();
  const rows: { i: number; from: number; to: number; ends: boolean }[] = [];
  for (let i = 0; i < loans.count; i++) {
    const from = at(loans.status, i);
    const to = at(loans.next, i);
    if (to < 0) continue;
    add(seen, from, to, 1);
    if (from >= OPEN) continue;
    // A loan that ends as planned was on time. It is not an early payoff.
    const due = at(balance, i) * (1 + at(rate, i) / aYear);
    const ends = at(left, i) <= 1 || due <= 1.01 * at(payment, i);
    const counted = to === PAID_OFF && ends ? 0 : to;
    add(counts, from, counted, 1);
    const period = at(loans.period, i);
    let table = byPeriod.get(period);
    if (!table) byPeriod.set(period, (table = zeros(OPEN, 7)));
    add(table, from, counted, 1);
    rows.push({ i, from, to, ends });
  }
  const start = settings.typed_moves ?? engine.starter_moves;
  const startWeight = settings.typed_moves ? engine.typed_weight : engine.starter_weight;
  const totals = counts.map(sum);
  const weights = totals.map((total) => total + startWeight);
  const chance = matrix(OPEN, 7, (i, j) => (cell(counts, i, j) + startWeight * cell(start, i, j)) / (weights[i] ?? 1));
  return {
    chance: keepOrder(chance, weights),
    payments: learnPayments(loans, rows, builtInPayments ?? plannedPayments(settings), aYear),
    seen,
    counted: totals,
    ownWeight: sum(totals) / sum(weights),
    weights,
    byStep: [...byPeriod].sort(([a], [b]) => a - b).map(([, table]) => table),
  };
}

/**
 * Make sure a later loan is never safer than a less late one. With few loans, luck can make a late
 * band look safer than the band before it. Neighbouring bands in the wrong order are averaged.
 */
export function keepOrder(chance: Matrix, weights: number[]): Matrix {
  const order = [PAID_OFF, 0, 1, 2, 3, 4, DEFAULT];
  const atLeast = chance.map((row) => {
    const result = new Array<number>(8).fill(0);
    for (let k = 6; k >= 0; k--) result[k] = (result[k + 1] ?? 0) + (row[order[k] ?? 0] ?? 0);
    return result;
  });
  for (let k = 1; k < 7; k++) {
    rising(atLeast.map((row) => row[k] ?? 0), weights).forEach((value, i) => {
      const row = atLeast[i];
      if (row) row[k] = value;
    });
  }
  return atLeast.map((row) => {
    row[0] = 1;
    const result = new Array<number>(7).fill(0);
    order.forEach((column, k) => {
      result[column] = Math.max(0, (row[k] ?? 0) - (row[k + 1] ?? 0));
    });
    const total = sum(result);
    return result.map((value) => value / total);
  });
}

/** The closest list that never falls, found by averaging neighbours. */
function rising(values: number[], weights: number[]): number[] {
  const blocks: { value: number; weight: number; size: number }[] = [];
  values.forEach((value, i) => {
    let last = { value, weight: weights[i] ?? 1, size: 1 };
    for (let before = blocks.at(-1); before && before.value > last.value; before = blocks.at(-1)) {
      const weight = before.weight + last.weight;
      last = {
        value: (before.value * before.weight + last.value * last.weight) / weight,
        weight,
        size: before.size + last.size,
      };
      blocks.pop();
    }
    blocks.push(last);
  });
  return blocks.flatMap(({ value, size }) => new Array<number>(size).fill(value));
}

/** Payments that must have arrived for each move, worked out from the days alone. */
export function plannedPayments(settings: Settings): Matrix {
  const step = STEP_DAYS[settings.time_step];
  const starts = [0, ...settings.late_bands];
  return matrix(OPEN, OPEN + 1, (i, j) => {
    if (j === DEFAULT) return 0;
    if (i !== j) return Math.max(0, 1 - ((starts[j] ?? 0) - (starts[i] ?? 0)) / step);
    const end = settings.late_bands[i];
    if (i === 0) return 1;
    return end === undefined ? 0 : Math.min(1, step / (end - (starts[i] ?? 0)));
  });
}

/** Compare what was paid with what was due, for each kind of move. */
function learnPayments(
  loans: Loans,
  rows: { i: number; from: number; to: number; ends: boolean }[],
  usual: Matrix,
  aYear: number,
): Matrix {
  const { balance, interest_rate: rate, scheduled_payment: payment, amount_paid: amount } = loans.numbers;
  const hasPaid = rows.some(({ i }) => !Number.isNaN(at(amount, i)));
  const [got, wanted, count] = [zeros(OPEN, 6), zeros(OPEN, 6), zeros(OPEN, 6)];
  for (const { i, from, to, ends } of rows) {
    if (to >= PAID_OFF || ends || (to === DEFAULT && !hasPaid)) continue;
    const follows = at(loans.loan, i + 1) === at(loans.loan, i) && at(loans.period, i + 1) === at(loans.period, i) + 1;
    if (!follows) continue;
    // The payment for a move sits on the row after it.
    const interest = (at(balance, i) * at(rate, i)) / aYear;
    const paid = hasPaid ? at(amount, i + 1) : at(balance, i) - at(balance, i + 1);
    const due = hasPaid ? at(payment, i) : at(payment, i) - interest;
    if (Number.isNaN(paid) || !(due > 0)) continue;
    add(got, from, to, paid);
    add(wanted, from, to, due);
    add(count, from, to, 1);
  }
  const weight = engine.payment_weight;
  return usual.map((row, i) =>
    row.map((planned, j) => {
      const seen = cell(count, i, j);
      if (!seen) return planned;
      const found = Math.min(Math.max(cell(got, i, j) / cell(wanted, i, j), 0), 12);
      return (found * seen + planned * weight) / (seen + weight);
    }),
  );
}
