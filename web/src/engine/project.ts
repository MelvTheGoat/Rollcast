// Move every loan forward step by step and add up the money.
//
// For each loan we keep, for each open status, the chance that the loan is there and the balance
// expected there. One step is then simple arithmetic.

import { DEFAULT, OPEN, PAID_OFF, type Matrix, type Moving, type StepMoves } from "./moves.ts";
import { STATUSES } from "./trees.ts";

/** The open loans on the report date. Each list has one value for each loan. */
export interface Book {
  count: number;
  balance: Float64Array;
  rate: Float64Array;
  payment: Float64Array;
  stepsLeft: Float64Array;
  status: Float64Array;
}

/** Money for the whole book, one value for each step. */
export interface Totals {
  principal: number[];
  interest: number[];
  defaults: number[];
  defaultCount: number[];
  balance: number[];
}

/** A table of payments as one list, with an empty place for "paid off" in each row. */
export const flatPayments = (payments: Matrix): Float64Array =>
  Float64Array.from(payments.flatMap((row) => [...row, 0]));

/** One loan on its way. The results of the last step are in the public fields. */
export class Walker {
  chance = new Float64Array(OPEN);
  balance = new Float64Array(OPEN);
  principal = 0;
  interest = 0;
  defaults = 0;
  defaultChance = 0;
  private nextChance = new Float64Array(OPEN);
  private nextBalance = new Float64Array(OPEN);

  start(status: number, balance: number): void {
    this.chance.fill(0);
    this.balance.fill(0);
    this.principal = this.interest = this.defaults = this.defaultChance = 0;
    if (status < 0) return;
    this.chance[status] = 1;
    this.balance[status] = balance;
  }

  get owed(): number {
    const b = this.balance as unknown as [number, number, number, number, number];
    return b[0] + b[1] + b[2] + b[3] + b[4];
  }

  /** Move the loan by one step. "endsNow" is true in the step of its end date. */
  step(moves: StepMoves, payments: Float64Array, rate: number, payment: number, endsNow: boolean): void {
    const { chance, balance, nextChance, nextBalance } = this;
    nextChance.fill(0);
    nextBalance.fill(0);
    let principal = 0;
    let interest = 0;
    let defaults = 0;
    let defaultChance = 0;
    const { size, from, to, chance: shares } = moves;
    for (let m = 0; m < size; m++) {
      const i = from[m] as number;
      const here = chance[i] as number;
      const share = shares[m] as number;
      if (here === 0 || share === 0) continue;
      const j = to[m] as number;
      const part = here * share;
      const owed = (balance[i] as number) * share;
      const fullInterest = owed * rate;
      if (j === PAID_OFF) {
        principal += owed;
        interest += fullInterest;
        continue;
      }
      const count = payments[i * STATUSES + j] as number;
      const paid = count * payment * part;
      const paidInterest = Math.min(paid, count * fullInterest);
      const paidDown = Math.min(paid - paidInterest, owed);
      if (j === DEFAULT) {
        principal += paidDown;
        interest += paidInterest;
        defaults += owed - paidDown;
        defaultChance += part;
        continue;
      }
      // The last payment clears the loan. So does the end date of a loan that is on time.
      if (paid >= (owed + fullInterest) * (1 - 1e-9) || (endsNow && i === 0 && j === 0)) {
        principal += owed;
        interest += fullInterest;
        continue;
      }
      principal += paidDown;
      interest += paidInterest;
      nextChance[j] = (nextChance[j] as number) + part;
      nextBalance[j] = (nextBalance[j] as number) + owed - paidDown;
    }
    this.principal = principal;
    this.interest = interest;
    this.defaults = defaults;
    this.defaultChance = defaultChance;
    this.chance = nextChance;
    this.balance = nextBalance;
    this.nextChance = chance;
    this.nextBalance = balance;
  }
}

/** Run the book through the moves of each step and add up the money. */
export function project(book: Book, moving: Moving, payments: Matrix): Totals {
  const paid = flatPayments(payments);
  const empty = (): number[] => new Array<number>(moving.steps).fill(0);
  const totals: Totals = {
    principal: empty(),
    interest: empty(),
    defaults: empty(),
    defaultCount: empty(),
    balance: empty(),
  };
  const walker = new Walker();
  for (let i = 0; i < book.count; i++) {
    const [rate, payment, left] = [book.rate[i] ?? 0, book.payment[i] ?? 0, book.stepsLeft[i] ?? 0];
    walker.start(book.status[i] ?? 0, book.balance[i] ?? 0);
    for (let t = 0; t < moving.steps; t++) {
      walker.step(moving.at(t, i), paid, rate, payment, left === t + 1);
      totals.principal[t] = (totals.principal[t] ?? 0) + walker.principal;
      totals.interest[t] = (totals.interest[t] ?? 0) + walker.interest;
      totals.defaults[t] = (totals.defaults[t] ?? 0) + walker.defaults;
      totals.defaultCount[t] = (totals.defaultCount[t] ?? 0) + walker.defaultChance;
      totals.balance[t] = (totals.balance[t] ?? 0) + walker.owed;
    }
  }
  return totals;
}
