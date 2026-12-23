// Change a table of moves to fit a better or worse economy.

import { DEFAULT, OPEN, PAID_OFF, cell, keepOrder, matrix, sameForAll, sum, type Matrix, type Moving } from "./moves.ts";
import { STEPS_IN_YEAR, type Change, type Settings, type TimeStep } from "./settings.ts";
import { engine } from "./spec.ts";

/** The change in unemployment at each step: it rises, stays at its peak, then goes back. */
export function unemploymentPath(peak: number, steps: number, timeStep: TimeStep): number[] {
  const { rise, hold, fall } = engine.economy_months;
  return Array.from({ length: steps }, (_, i) => {
    const month = ((i + 1) * 12) / STEPS_IN_YEAR[timeStep];
    if (month <= rise) return (peak * month) / rise;
    if (month <= rise + hold) return peak;
    return peak * Math.max(0, 1 - (month - rise - hold) / fall);
  });
}

/** Raise the odds that a loan falls further behind. "push" is added to the log of the odds. */
export function getWorse(chance: Matrix, push: number): Matrix {
  return chance.map((row, i) => {
    const isWorse = (j: number): boolean => j > i && j <= DEFAULT;
    const share = sum(row.filter((_, j) => isWorse(j)));
    if (!(share > 0 && share < 1)) return row.slice();
    const raised = (share * Math.exp(push)) / (1 - share + share * Math.exp(push));
    return row.map((value, j) => value * (isWorse(j) ? raised / share : (1 - raised) / (1 - share)));
  });
}

/** Chance that a loan that is on time today defaults within some steps. */
function defaultShare(chance: Matrix, steps: number): number {
  let place = [1, 0, 0, 0, 0];
  let failed = 0;
  for (let step = 0; step < steps; step++) {
    const now = place;
    failed += sum(now.map((share, i) => share * cell(chance, i, DEFAULT)));
    place = now.map((_, j) => sum(now.map((share, i) => share * cell(chance, i, j))));
  }
  return failed;
}

/** Find the push on each move that lifts defaults over two years by the wanted effect. */
export function pushForOnePoint(chance: Matrix, effect: number, timeStep: TimeStep): number {
  const steps = Math.round((engine.effect_months * STEPS_IN_YEAR[timeStep]) / 12);
  const before = defaultShare(chance, steps);
  if (effect === 0 || before === 0) return effect;
  const wanted = before * Math.exp(effect);
  let low = 0;
  let high = 3;
  for (let i = 0; i < 50; i++) {
    const middle = (low + high) / 2;
    if (defaultShare(getWorse(chance, middle), steps) < wanted) low = middle;
    else high = middle;
  }
  return (low + high) / 2;
}

/** Raise or lower early payoffs. The other moves share the difference. */
export function changeEarlyPayoff(chance: Matrix, change: number): Matrix {
  return matrix(OPEN, 7, (i, j) => {
    const paid = cell(chance, i, PAID_OFF);
    const others = 1 - paid;
    const raised = others > 0 ? Math.min(paid * (1 + change), 1) : 1;
    if (j === PAID_OFF) return raised;
    return others > 0 ? (cell(chance, i, j) * (1 - raised)) / others : 0;
  });
}

/** One table of moves for each step of a scenario. */
export function scenarioMoves(
  chance: Matrix,
  weights: number[],
  scenario: Change,
  settings: Settings,
  steps: number,
): Moving {
  const start = changeEarlyPayoff(chance, scenario.early_payoff_change);
  const made = new Map<number, Matrix>();
  return sameForAll(
    scenarioPushes(chance, scenario, settings, steps).map((push) => {
      let table = made.get(push);
      if (!table) made.set(push, (table = keepOrder(getWorse(start, push), weights)));
      return table;
    }),
  );
}

/** What the economy adds to the log of the odds of getting worse, at each step. */
export function scenarioPushes(chance: Matrix, scenario: Change, settings: Settings, steps: number): number[] {
  const push = pushForOnePoint(chance, settings.unemployment_effect, settings.time_step);
  return unemploymentPath(scenario.unemployment_change, steps, settings.time_step).map((points) => push * points);
}
