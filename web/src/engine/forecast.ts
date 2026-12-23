// Make a full forecast from checked loans: cash, losses, provision and late loans.

import web from "../../package.json" with { type: "json" };
import { scenarioMoves } from "./economy.ts";
import type { CheckedLoans, Loans, Problem } from "./loans.ts";
import { DEFAULT, OPEN, cell, learnMoves, sum, type Matrix, type Moves } from "./moves.ts";
import { project, type Book, type Totals } from "./project.ts";
import { expectedLoss, lifetimeSteps, oldDefaultLosses, stageOf } from "./provision.ts";
import { MEASURES, pastRange, type Range } from "./ranges.ts";
import { learnRecovery, oldDefaults, recoveries, type OldDefault, type Recovery } from "./recovery.ts";
import { STEPS_IN_YEAR, statusLabels, type Change, type Settings, type Scenario, type TimeStep } from "./settings.ts";
import { engine, statuses } from "./spec.ts";
import { dayParts, isoDate, lastDay, readDate } from "./values.ts";

const HIDDEN = 3;

export interface Amount {
  value: number;
  low: number | null;
  high: number | null;
}

export interface ForecastStep {
  date: string;
  cash: Amount;
  principal: number;
  interest: number;
  recoveries: Amount;
  defaults: Amount;
  default_count: number;
  net_loss: Amount;
  balance: number;
}

export interface BacktestRow {
  date: string;
  measure: "cash" | "defaults" | "net_loss";
  forecast: number;
  actual: number;
  simple_method: number;
}

export interface LateLoan {
  loan_id: string;
  days_late: number;
  balance: number;
  at_risk: number;
  reasons: string[];
}

export interface Provision {
  style: string;
  total: number;
  groups: { id: string; loans: number; balance: number; provision: number }[];
  by_scenario: { id: string; provision: number }[];
}

export interface Result {
  version: number;
  rollcast_version: string;
  book: {
    report_date: string;
    time_step: TimeStep;
    currency: string | null;
    loans: number;
    balance: number;
    default_balance: number;
    snapshots: number;
  };
  case: string;
  warnings: string[];
  problems: Problem[];
  settings: Settings;
  moves: { statuses: string[]; chance: Matrix; seen: Matrix; own_weight: number };
  scenarios: { id: string; steps: ForecastStep[] }[];
  provision: Provision;
  backtest: { hidden_steps: number; rows: BacktestRow[] } | null;
  late_loans: LateLoan[];
}

/** A forecast cannot be made. The message says what is missing. */
export class ForecastError extends Error {
  override name = "ForecastError";
}

/** Everything the engine needs: the open loans, the moves and the recoveries. */
export interface Learned {
  /** Row numbers of the open loans in the list of checked loans. */
  open: number[];
  book: Book;
  moves: Moves;
  recovery: Recovery;
  old: OldDefault[];
}

const at = (list: ArrayLike<number> | undefined, i: number): number => list?.[i] ?? Number.NaN;
const orZero = (value: number): number => (Number.isNaN(value) ? 0 : value);

/** Learn from all rows and take the open loans of the last step. */
export function learn(loans: Loans, settings: Settings): Learned {
  const aYear = STEPS_IN_YEAR[settings.time_step];
  const open: number[] = [];
  for (let i = 0; i < loans.count; i++) {
    if (at(loans.period, i) === 0 && at(loans.status, i) < OPEN && at(loans.numbers.balance, i) > 0) open.push(i);
  }
  const take = (list: ArrayLike<number> | undefined, scale = 1): Float64Array =>
    Float64Array.from(open, (i) => at(list, i) * scale);
  const { balance, interest_rate: rate, scheduled_payment: payment, steps_left: left } = loans.numbers;
  const book: Book = {
    count: open.length,
    balance: take(balance),
    rate: take(rate).map((value) => value / aYear),
    payment: take(payment),
    stepsLeft: take(left),
    status: take(loans.status),
  };
  return {
    open,
    book,
    moves: learnMoves(loans, settings),
    recovery: learnRecovery(loans, settings),
    old: oldDefaults(loans, aYear),
  };
}

/** The slow part of a forecast. It does not change with the scenarios or the provision rules. */
export interface Prepared {
  learned: Learned;
  likely: Range | null;
  backtest: Result["backtest"];
  backtestNote: string | null;
}

/** Learn from the loans and test the engine on their own past. */
export function prepare(checked: CheckedLoans): Prepared {
  const { loans, settings } = usable(checked);
  const learned = learn(loans, settings);
  const { book, moves, recovery } = learned;
  const likely = pastRange(book, moves, recovery.curve, settings.steps, settings.range);
  const [backtest, backtestNote] = makeBacktest(checked);
  return { learned, likely, backtest, backtestNote };
}

/** The loans and the report date, or a clear error if there can be no forecast. */
function usable(checked: CheckedLoans): { loans: Loans; settings: Settings; reportDate: string } {
  const { loans, settings, reportDate } = checked;
  if (!loans || reportDate === null) {
    throw new ForecastError("The loan file has a problem that must be fixed first.");
  }
  if (checked.snapshots < 3 && settings.typed_moves === null) {
    throw new ForecastError(
      "The file has fewer than three snapshots, so there is nothing to learn from. " +
        "Add more history, or type in your own chances to move.",
    );
  }
  return { loans, settings, reportDate };
}

/** Turn checked loans into a result in the shared format. */
export function makeForecast(checked: CheckedLoans, prepared = prepare(checked)): Result {
  const { loans, settings, reportDate } = usable(checked);
  const { learned, likely, backtest, backtestNote } = prepared;
  const { book, moves, old } = learned;
  const dates = stepDates(reportDate, settings.steps, settings.time_step);
  const { codes, words } = loans.texts.currency ?? { codes: [], words: [] };
  const currency = words[codes.find((code) => code >= 0) ?? -1];
  return {
    version: 1,
    rollcast_version: web.version,
    book: {
      report_date: reportDate,
      time_step: settings.time_step,
      currency: currency?.toUpperCase() ?? null,
      loans: book.count,
      balance: sum(book.balance),
      default_balance: sum(old.map((loan) => loan.balance)),
      snapshots: checked.snapshots,
    },
    case: checked.case,
    warnings: warningsFor(checked, learned, likely, backtestNote),
    problems: checked.problems,
    settings,
    moves: {
      statuses: statuses.map((status) => status.id),
      chance: [...moves.chance, [0, 0, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 0, 1]],
      seen: moves.seen,
      own_weight: moves.ownWeight,
    },
    scenarios: settings.scenarios.map((scenario) => ({
      id: scenario.id,
      steps: forecastSteps(learned, scenario, settings, dates, likely),
    })),
    provision: makeProvision(learned, loans, settings).provision,
    backtest,
    late_loans: lateLoans(learned, loans, settings),
  };
}

/** The last day of each step: month ends, or every seventh day. */
export function stepDates(start: string, steps: number, timeStep: TimeStep): string[] {
  const first = readDate(start) ?? 0;
  const [year, month] = dayParts(first);
  return Array.from({ length: steps }, (_, i) =>
    isoDate(timeStep === "week" ? first + 7 * (i + 1) : lastDay(year, month + i + 1)),
  );
}

/** Project the book under one scenario. Return the totals and the recoveries. */
export function runScenario(learned: Learned, scenario: Change, settings: Settings, steps: number): [Totals, number[]] {
  const { book, moves, recovery, old } = learned;
  const tables = scenarioMoves(moves.chance, moves.weights, scenario, settings, steps);
  const totals = project(book, tables, moves.payments);
  return [totals, recoveries(scenarioCurve(recovery.curve, scenario), totals.defaults, old)];
}

/** The recovery curve under a scenario. It never adds up to more than 1. */
function scenarioCurve(curve: number[], scenario: Change): number[] {
  const changed = curve.map((share) => share * (1 + scenario.recovery_change));
  const total = Math.max(1, sum(changed));
  return changed.map((share) => share / total);
}

function forecastSteps(
  learned: Learned,
  scenario: Scenario,
  settings: Settings,
  dates: string[],
  likely: Range | null,
): ForecastStep[] {
  const [totals, back] = runScenario(learned, scenario, settings, dates.length);
  return dates.map((date, t) => {
    const [principal, interest] = [totals.principal[t] ?? 0, totals.interest[t] ?? 0];
    const [failed, returned] = [totals.defaults[t] ?? 0, back[t] ?? 0];
    const values = {
      cash: principal + interest + returned,
      recoveries: returned,
      defaults: failed,
      net_loss: failed - returned,
    };
    const amounts = Object.fromEntries(
      MEASURES.map((name) => {
        const [low, high] = likely?.around(name, t, values[name]) ?? [null, null];
        return [name, { value: values[name], low, high }];
      }),
    ) as Record<(typeof MEASURES)[number], Amount>;
    return {
      date,
      cash: amounts.cash,
      principal,
      interest,
      recoveries: amounts.recoveries,
      defaults: amounts.defaults,
      default_count: totals.defaultCount[t] ?? 0,
      net_loss: amounts.net_loss,
      balance: totals.balance[t] ?? 0,
    };
  });
}

/** The provision, and what each open loan adds to it. The lists have one value for each loan. */
export interface ProvisionDetail {
  provision: Provision;
  /** 1, 2 or 3 for IFRS 9. 0 for CECL. */
  stage: number[];
  /** The loss that counts for each loan, for each scenario. */
  byScenario: Float64Array[];
  /** The same for the loans that are already in default. */
  oldByScenario: number[][];
}

/** The provision, with the scenarios weighted. */
export function makeProvision(learned: Learned, loans: Loans, settings: Settings): ProvisionDetail {
  const { book, moves, recovery, old, open } = learned;
  const isStaged = settings.provision.style === "ifrs9";
  const stage = open.map((i) => (isStaged ? stageOf(at(loans.numbers.days_late, i), settings) : 0));
  const discount = settings.provision.discount === "loan_rate";
  const steps = lifetimeSteps(book, settings);
  const loss = new Float64Array(book.count);
  const byScenario: Provision["by_scenario"] = [];
  const details: Float64Array[] = [];
  const oldByScenario: number[][] = [];
  let oldTotal = 0;
  for (const scenario of settings.scenarios) {
    const tables = scenarioMoves(moves.chance, moves.weights, scenario, settings, steps);
    const curve = scenarioCurve(recovery.curve, scenario);
    const each = expectedLoss(book, tables, moves.payments, curve, settings);
    const oldLosses = oldDefaultLosses(old, curve, discount);
    const oldLoss = sum(oldLosses);
    oldByScenario.push(oldLosses);
    const mine = Float64Array.from(stage, (number, i) => at(number === 1 ? each.early : each.lifetime, i));
    mine.forEach((value, i) => {
      loss[i] = at(loss, i) + scenario.weight * value;
    });
    details.push(mine);
    byScenario.push({ id: scenario.id, provision: sum(mine) + oldLoss });
    oldTotal += scenario.weight * oldLoss;
  }
  const held = old.filter((loan) => loan.balance > 0);
  const oldBalance = sum(old.map((loan) => loan.balance));
  const names: [number, string][] = isStaged
    ? [[1, "stage_1"], [2, "stage_2"], [3, "stage_3"]]
    : [[0, "all"]];
  const groups = names.map(([number, id], place) => {
    const isLast = place === names.length - 1;
    const here = stage.flatMap((value, i) => (value === number ? [i] : []));
    return {
      id,
      loans: here.length + (isLast ? held.length : 0),
      balance: sum(here.map((i) => at(book.balance, i))) + (isLast ? oldBalance : 0),
      provision: sum(here.map((i) => at(loss, i))) + (isLast ? oldTotal : 0),
    };
  });
  const total = sum(loss) + oldTotal;
  const provision = { style: settings.provision.style, total, groups, by_scenario: byScenario };
  return { provision, stage, byScenario: details, oldByScenario };
}

/** The chance that a loan in each open status ever defaults. The last value is default. */
export function failureChance(chance: Matrix, steps: number): number[] {
  let value = [0, 0, 0, 0, 0, 1];
  for (let step = 0; step < steps; step++) {
    const now = value;
    value = [...chance.map((row) => sum(now.map((fails, j) => fails * (row[j] ?? 0)))), 1];
  }
  return value;
}

/** Write a share as a percent. Halves go up, the same as in Python. */
export function percent(share: number, places = 0): string {
  const scale = 10 ** places;
  return `${(Math.floor(share * 100 * scale + 0.5) / scale).toFixed(places)}%`;
}

/** Late loans, with most money at risk in the next step first. */
function lateLoans(learned: Learned, loans: Loans, settings: Settings): LateLoan[] {
  const { moves, book, recovery, open } = learned;
  const labels = statusLabels(settings);
  const fails = failureChance(moves.chance, lifetimeSteps(book, settings));
  // If everything comes back, a tiny rounding error must not decide the order.
  const share = 1 - sum(recovery.curve);
  const lost = share > 1e-12 ? share : 0;
  const late = open.filter((i) => at(loans.status, i) > 0);
  const { balance, days_late: daysLate } = loans.numbers;
  const owedLate = sum(late.map((i) => at(balance, i)));
  const result = late.map((i) => {
    const place = at(loans.status, i);
    const [owed, days] = [at(balance, i), at(daysLate, i)];
    let [falls, risk] = [0, 0];
    for (let j = place + 1; j <= DEFAULT; j++) {
      falls += cell(moves.chance, place, j);
      risk += cell(moves.chance, place, j) * (fails[j] ?? 0);
    }
    return {
      loan_id: loans.ids[at(loans.loan, i)] ?? "",
      days_late: days,
      balance: owed,
      at_risk: owed * lost * risk,
      reasons: [
        `It is ${Math.floor(days + 0.5)} days late.`,
        `Of loans ${labels[statuses[place]?.id ?? ""] ?? ""}, about ${percent(falls)} ` +
          `get worse in the next ${settings.time_step}.`,
        `It holds ${percent(owed / owedLate, 1)} of all the money owed by late loans.`,
      ],
    };
  });
  return result.sort((a, b) => b.at_risk - a.at_risk || (a.loan_id < b.loan_id ? -1 : 1));
}

function warningsFor(
  checked: CheckedLoans,
  { moves, recovery }: Learned,
  likely: Range | null,
  backtestNote: string | null,
): string[] {
  const { settings } = checked;
  const labels = statusLabels(settings);
  const warnings: string[] = [];
  if (checked.snapshots < 3) {
    warnings.push("This result uses only the chances you typed in. It has not been tested on your loans.");
  } else {
    const start = settings.typed_moves ? engine.typed_weight : engine.starter_weight;
    const few = moves.weights.flatMap((weight, i) =>
      weight - start < engine.few_moves ? [labels[statuses[i]?.id ?? ""] ?? ""] : [],
    );
    if (few.length) {
      warnings.push(
        `Fewer than ${engine.few_moves} moves were seen for these groups, so their ` +
          `chances are weak: ${few.join(", ")}.`,
      );
    }
  }
  const isTyped = settings.recovery.share !== null;
  if (!isTyped && !recovery.learned) {
    warnings.push(
      "The file does not show any money coming back after a default. We count nothing back. " +
        "Type in a recovery share if you know it.",
    );
  } else if (!isTyped && recovery.defaultsSeen < engine.few_defaults) {
    warnings.push(`Recoveries were learned from only ${recovery.defaultsSeen} defaults, so they are weak.`);
  }
  if (!likely) warnings.push("There is not enough history to show a likely range.");
  if (backtestNote) warnings.push(backtestNote);
  return warnings;
}

// The test on the user's own past

/** Hide the last three steps, forecast them and compare. Also try a simple method. */
export function makeBacktest(checked: CheckedLoans): [Result["backtest"], string | null] {
  const { loans, settings } = checked;
  if (!loans || checked.snapshots < 6) {
    return [null, "There is not enough history for a test on your past. It needs six snapshots."];
  }
  const dayOf = new Map<number, number>();
  for (let i = 0; i < loans.count; i++) {
    const period = at(loans.period, i);
    dayOf.set(period, Math.max(dayOf.get(period) ?? -Infinity, at(loans.date, i)));
  }
  for (let period = 1 - 2 * HIDDEN; period <= 0; period++) {
    if (!dayOf.has(period)) {
      return [null, "A recent month or week is missing, so the test on your past was skipped."];
    }
  }
  const past = checked.asOf(isoDate(dayOf.get(-HIDDEN) ?? 0)).loans;
  if (!past) return [null, "The older rows could not be read on their own, so the test was skipped."];
  const learned = learn(past, settings);
  const calm = { unemployment_change: 0, recovery_change: 0, early_payoff_change: 0 };
  const [totals, back] = runScenario(learned, calm, settings, HIDDEN);
  const aYear = STEPS_IN_YEAR[settings.time_step];
  const known = new Set<string>();
  for (let i = 0; i < past.count; i++) {
    if (at(past.period, i) === 0) known.add(past.ids[at(past.loan, i)] ?? "");
  }
  const actual = actualFlows(loans, known, aYear);
  const everyone = actualFlows(loans, null, aYear);
  const simple = (name: BacktestRow["measure"]): number => {
    const flows = [-5, -4, -3].flatMap((period) => everyone.get(period) ?? []).filter((flow) => flow.opening);
    return sum(flows.map((flow) => flow[name] / flow.opening)) / Math.max(1, flows.length);
  };
  const owed = sum(learned.book.balance);
  const rows = Array.from({ length: HIDDEN }, (_, t) => {
    const [failed, returned] = [totals.defaults[t] ?? 0, back[t] ?? 0];
    const forecast = {
      cash: (totals.principal[t] ?? 0) + (totals.interest[t] ?? 0) + returned,
      defaults: failed,
      net_loss: failed - returned,
    };
    const period = t - HIDDEN + 1;
    return (["cash", "defaults", "net_loss"] as const).map((measure) => ({
      date: isoDate(dayOf.get(period) ?? 0),
      measure,
      forecast: forecast[measure],
      actual: actual.get(period)?.[measure] ?? 0,
      simple_method: simple(measure) * owed,
    }));
  });
  return [{ hidden_steps: HIDDEN, rows: rows.flat() }, null];
}

interface Flow {
  cash: number;
  defaults: number;
  net_loss: number;
  opening: number;
}

/** What really happened in each step to the loans that were there one step before. */
export function actualFlows(loans: Loans, known: Set<string> | null, aYear: number): Map<number, Flow> {
  const { balance, interest_rate: rate, amount_paid: amount } = loans.numbers;
  const { charged_off_amount: chargedOff, recovered_amount: recovered } = loans.numbers;
  const wanted = loans.ids.map((id) => known?.has(id) ?? true);
  let hasPaid = false;
  for (let i = 0; i < loans.count; i++) {
    if (wanted[at(loans.loan, i)] && !Number.isNaN(at(amount, i))) hasPaid = true;
  }
  const flows = new Map<number, Flow>();
  for (let i = 0; i < loans.count; i++) {
    if (!wanted[at(loans.loan, i)]) continue;
    const period = at(loans.period, i) + 1;
    let flow = flows.get(period);
    if (!flow) flows.set(period, (flow = { cash: 0, defaults: 0, net_loss: 0, opening: 0 }));
    const follows = at(loans.loan, i + 1) === at(loans.loan, i) && at(loans.period, i + 1) === period;
    const after = (list: ArrayLike<number> | undefined): number => (follows ? at(list, i + 1) : Number.NaN);
    const [before, status, next] = [at(balance, i), at(loans.status, i), at(loans.next, i)];
    let back = orZero(after(recovered));
    if (status === DEFAULT) back += orZero(after(amount));
    if (status < OPEN) {
      flow.opening += before;
      if (follows && hasPaid) flow.cash += orZero(after(amount));
      else if (next !== DEFAULT) {
        const drop = before - orZero(after(balance));
        if (drop > 0) flow.cash += drop + (before * at(rate, i)) / aYear;
      }
      if (next === DEFAULT) flow.defaults += after(chargedOff) > 0 ? after(chargedOff) : before;
    }
    flow.cash += back;
    flow.net_loss -= back;
  }
  for (const flow of flows.values()) flow.net_loss += flow.defaults;
  return flows;
}
