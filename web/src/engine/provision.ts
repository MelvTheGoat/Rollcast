// Work out how much money to set aside for losses, under IFRS 9 or CECL.

import { DEFAULT, OPEN, type Matrix, type Moving } from "./moves.ts";
import { Walker, flatPayments, type Book } from "./project.ts";
import type { OldDefault } from "./recovery.ts";
import { STEPS_IN_YEAR, type Settings } from "./settings.ts";
import { engine } from "./spec.ts";

const SWEEP = 6;
/** A loan has ended when less than this share of it is left. */
const SMALL = 1e-7;

/** The IFRS 9 stage of an open loan, from its days late. */
export function stageOf(daysLate: number, settings: Settings): number {
  const { stage_2_days: two, stage_3_days: three } = settings.provision;
  return 1 + (daysLate >= two ? 1 : 0) + (daysLate >= three ? 1 : 0);
}

/** The first status that is at or past the stage 3 line. */
export function failedFrom(settings: Settings): number {
  const place = settings.late_bands.findIndex((days) => days >= settings.provision.stage_3_days);
  return place < 0 ? DEFAULT : place + 1;
}

/** Steps until every loan has ended, with extra time for late loans to catch up. */
export function lifetimeSteps(book: Book, settings: Settings): number {
  const extra = Math.round((engine.extra_months * STEPS_IN_YEAR[settings.time_step]) / 12);
  let longest = 0;
  for (const left of book.stepsLeft) longest = Math.max(longest, left);
  return Math.min(longest + extra, engine.last_step);
}

/**
 * The expected loss of each open loan. A loan in stage 1 counts the loss from failing in the next
 * 12 months. All others count the loss over their whole life.
 *
 * A loan fails when it reaches the stage 3 line. The loss is counted in full even if the default
 * itself comes later than 12 months from now.
 */
export function expectedLoss(
  book: Book,
  moving: Moving,
  payments: Matrix,
  curve: number[],
  settings: Settings,
  stage: number[],
): Float64Array {
  const discount = settings.provision.discount === "loan_rate";
  const aYear = Math.round(STEPS_IN_YEAR[settings.time_step]);
  const line = failedFrom(settings);
  const paid = flatPayments(payments);
  const loss = new Float64Array(book.count);
  const [healthy, failing] = [new Walker(), new Walker()];
  const lostShares = new Map<number, number>();
  for (let i = 0; i < book.count; i++) {
    const [rate, payment, left] = [book.rate[i] ?? 0, book.payment[i] ?? 0, book.stepsLeft[i] ?? 0];
    const balance = book.balance[i] ?? 0;
    healthy.start(book.status[i] ?? 0, balance);
    failing.start(-1, 0);
    const isShort = stage[i] === 1;
    let total = 0;
    let today = 1;
    for (let t = 1; t <= moving.steps; t++) {
      const moves = moving.at(t - 1, i);
      if (discount) today /= 1 + rate;
      failing.step(moves, paid, rate, payment, left === t);
      if (t > aYear && isShort) healthy.start(-1, 0);
      else healthy.step(moves, paid, rate, payment, left === t);
      total += (failing.defaults + healthy.defaults) * today;
      if (t <= aYear) {
        for (let k = line; k < OPEN; k++) {
          failing.chance[k] = (failing.chance[k] ?? 0) + (healthy.chance[k] ?? 0);
          failing.balance[k] = (failing.balance[k] ?? 0) + (healthy.balance[k] ?? 0);
          healthy.chance[k] = 0;
          healthy.balance[k] = 0;
        }
      }
      if (t % SWEEP === 0 && healthy.owed + failing.owed <= SMALL * balance) break;
    }
    let lost = lostShares.get(rate);
    if (lost === undefined) lostShares.set(rate, (lost = lostShare(curve, discount ? rate : 0)));
    loss[i] = total * lost;
  }
  return loss;
}

/** The share of a defaulted balance that never comes back. */
function lostShare(curve: number[], rate: number): number {
  return curve.reduce((lost, share, age) => lost - share * (1 + rate) ** -age, 1);
}

/** What will be lost on each loan in default that is still on the books. */
export function oldDefaultLosses(old: OldDefault[], curve: number[], discount: boolean): number[] {
  return old.map(({ lost, age, balance, rate }) => {
    if (balance <= 0) return 0;
    let back = 0;
    for (let k = age + 1; k < curve.length; k++) {
      back += (curve[k] ?? 0) * (discount ? (1 + rate) ** -(k - age) : 1);
    }
    return Math.max(0, balance - lost * back);
  });
}
