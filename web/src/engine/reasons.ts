// Say in plain words why the built-in model sees more risk in a loan.
//
// One group of facts at a time is set to the value of the middle loan in the book. The more the
// risk falls, the more that group of facts explains.

import reasonsFile from "../../../src/rollcast/spec/reasons.json" with { type: "json" };
import { SIZE, middleOf, type BuiltIn, type Facts, type LoanMoves } from "./builtIn.ts";
import { PAID_OFF, cell } from "./moves.ts";
import { STATUSES } from "./trees.ts";
import { percent, whole } from "./values.ts";

/** Finds the facts that raise the risk of a loan the most, with the largest first. */
export function causeFinder(model: BuiltIn, byLoan: LoanMoves, facts: Facts[]): (loan: number) => string[] {
  const reasons = reasonsFile.reasons
    .filter(({ shown }) => facts.some((mine) => !Number.isNaN(mine[shown])))
    .map((reason) => ({
      ...reason,
      usual: Object.fromEntries(reason.facts.map((name) => [name, middleOf(facts, name)])),
      write: reason.kind === "share" ? percent : whole,
    }));
  return (loan) => {
    const mine = facts[loan] ?? {};
    const place = mine.status_at_date ?? 0;
    const { kind, time, change } = byLoan.parts;
    const first = kind(loan, 0) * SIZE + place * STATUSES;
    /** The log of the odds that the loan falls further behind. */
    const odds = (changed: Facts): number => {
      const scores = new Float64Array(SIZE);
      const row = Float32Array.from(model.loan.facts, (name) => changed[name] ?? Number.NaN);
      model.loan.addScores([row], 1 << place, scores);
      let [worse, rest] = [0, 0];
      for (let j = 0; j < STATUSES; j++) {
        const score = (scores[place * STATUSES + j] ?? 0) + cell(change, place, j);
        const raised = Math.exp(score) * (time[first + j] ?? 0);
        if (j > place && j !== PAID_OFF) worse += raised;
        else rest += raised;
      }
      return Math.log(worse / rest);
    };
    const before = odds(mine);
    return reasons
      .map((reason) => ({ reason, effect: before - odds({ ...mine, ...reason.usual }) }))
      .filter(({ reason: { shown, usual }, effect }) => {
        const value = mine[shown] ?? Number.NaN;
        return effect >= reasonsFile.smallest_effect && !Number.isNaN(value) && value !== usual[shown];
      })
      .sort((a, b) => b.effect - a.effect)
      .map(({ reason: { shown, usual, text, write } }) =>
        text
          .replace("{value}", write(mine[shown] ?? 0))
          .replace("{middle}", write(usual[shown] ?? 0))
          .replace("{months_known}", whole(mine.months_known ?? 0)),
      );
  };
}
