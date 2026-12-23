// Move every loan forward step by step and add up the money.
//
// For each loan we keep, for each open status, the chance that the loan is there and the balance
// expected there. One step is then simple arithmetic.

import { DEFAULT, OPEN, PAID_OFF, type Matrix, type Moving } from "./moves.ts";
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
  step(moves: Float64Array, payments: Float64Array, rate: number, payment: number, endsNow: boolean): void {
    const { chance, balance, nextChance, nextBalance } = this;
    nextChance.fill(0);
    nextBalance.fill(0);
    let principal = 0;
    let interest = 0;
    let defaults = 0;
    let defaultChance = 0;
    for (let i = 0; i < OPEN; i++) {
      const here = chance[i] as number;
      if (here === 0) continue;
      const row = i * STATUSES;
      const owed = balance[i] as number;
      const due = owed * rate;
      const full = (owed + due) * (1 - 1e-9);
      const planned = payment * here;
      let cleared = moves[row + PAID_OFF] as number;
      for (let j = 0; j <= DEFAULT; j++) {
        const share = moves[row + j] as number;
        const count = payments[row + j] as number;
        const paid = count * planned;
        // The last payment clears the loan. So does the end date of a loan that is on time.
        if (j !== DEFAULT && (paid >= full || (endsNow && i === 0 && j === 0))) {
          cleared += share;
          continue;
        }
        const paidInterest = Math.min(paid, count * due);
        const paidDown = Math.min(paid - paidInterest, owed);
        principal += share * paidDown;
        interest += share * paidInterest;
        if (j === DEFAULT) {
          defaults += share * (owed - paidDown);
          defaultChance += share * here;
        } else {
          nextChance[j] = (nextChance[j] as number) + share * here;
          nextBalance[j] = (nextBalance[j] as number) + share * (owed - paidDown);
        }
      }
      principal += cleared * owed;
      interest += cleared * due;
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

/** The totals of a book that was cut into pieces. */
export function addTotals(pieces: Totals[]): Totals {
  const [first, ...rest] = pieces;
  if (!first) throw new Error("there is nothing to add up");
  const add = (name: keyof Totals): number[] =>
    first[name].map((value, t) => rest.reduce((total, piece) => total + (piece[name][t] ?? 0), value));
  return {
    principal: add("principal"),
    interest: add("interest"),
    defaults: add("defaults"),
    defaultCount: add("defaultCount"),
    balance: add("balance"),
  };
}
