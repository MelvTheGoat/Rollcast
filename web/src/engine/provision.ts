// Work out how much money to set aside for losses, under IFRS 9 or CECL.

import { DEFAULT, OPEN, type Matrix } from "./moves.ts";
import { Walker, allStepMoves, type Book } from "./project.ts";
import type { OldDefault } from "./recovery.ts";
import { STEPS_IN_YEAR, type Settings } from "./settings.ts";
import { engine } from "./spec.ts";

const SWEEP = 6;

/** Expected loss of each open loan. "early" counts only loans that fail soon. */
export interface LoanLoss {
  lifetime: Float64Array;
  early: Float64Array;
}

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
 * The loss of each open loan: over its life, and from failing in the next 12 months.
 *
 * A loan fails when it reaches the stage 3 line. The loss is counted in full even if the default
 * itself comes later than 12 months from now.
 */
export function expectedLoss(
  book: Book,
  tables: Matrix[],
  payments: Matrix,
  curve: number[],
  settings: Settings,
): LoanLoss {
  const discount = settings.provision.discount === "loan_rate";
  const aYear = Math.round(STEPS_IN_YEAR[settings.time_step]);
  const line = failedFrom(settings);
  const steps = allStepMoves(tables, payments);
  const lifetime = new Float64Array(book.count);
  const early = new Float64Array(book.count);
  const [healthy, failing] = [new Walker(), new Walker()];
  const lostShares = new Map<number, number>();
  for (let i = 0; i < book.count; i++) {
    const [rate, payment, left] = [book.rate[i] ?? 0, book.payment[i] ?? 0, book.stepsLeft[i] ?? 0];
    const balance = book.balance[i] ?? 0;
    healthy.start(book.status[i] ?? 0, balance);
    failing.start(-1, 0);
    let [soon, later] = [0, 0];
    let today = 1;
    for (let t = 1; t <= steps.length; t++) {
      const moves = steps[t - 1];
      if (!moves) break;
      if (discount) today /= 1 + rate;
      failing.step(moves, rate, payment, left === t);
      healthy.step(moves, rate, payment, left === t);
      soon += failing.defaults * today;
      if (t > aYear) later += healthy.defaults * today;
      else {
        soon += healthy.defaults * today;
        for (let k = line; k < OPEN; k++) {
          failing.chance[k] = (failing.chance[k] ?? 0) + (healthy.chance[k] ?? 0);
          failing.balance[k] = (failing.balance[k] ?? 0) + (healthy.balance[k] ?? 0);
          healthy.chance[k] = 0;
          healthy.balance[k] = 0;
        }
      }
      if (t % SWEEP === 0 && healthy.owed + failing.owed <= 1e-9 * balance) break;
    }
    let lost = lostShares.get(rate);
    if (lost === undefined) lostShares.set(rate, (lost = lostShare(curve, discount ? rate : 0)));
    early[i] = soon * lost;
    lifetime[i] = (soon + later) * lost;
  }
  return { lifetime, early };
}

/** The share of a defaulted balance that never comes back. */
function lostShare(curve: number[], rate: number): number {
  return curve.reduce((lost, share, age) => lost - share * (1 + rate) ** -age, 1);
}

/** What will be lost on loans in default that are still on the books. */
export function oldDefaultLoss(old: OldDefault[], curve: number[], discount: boolean): number {
  let total = 0;
  for (const { lost, age, balance, rate } of old) {
    if (balance <= 0) continue;
    let back = 0;
    for (let k = age + 1; k < curve.length; k++) {
      back += (curve[k] ?? 0) * (discount ? (1 + rate) ** -(k - age) : 1);
    }
    total += Math.max(0, balance - lost * back);
  }
  return total;
}
