// Say why a forecast changed since an earlier month.
//
// The change is split into five causes. We go from the old forecast to the new one in five steps
// and replace one part at a time, so the causes always add up to the whole change:
//
//   size         more or less money is owed, with everything else as before
//   lateness     more or fewer loans are late
//   loans        the loans themselves are different, such as their rates, age or time left
//   moves        loans like these now fall behind, catch up or pay off more or less often
//   recoveries   more or less money comes back after a default

import { LoanMoves, SIZE } from "./builtIn.ts";
import { ForecastError, learn, makeProvision, runScenarios, type Learned } from "./forecast.ts";
import type { CheckedLoans, Loans } from "./loans.ts";
import { OPEN, sum } from "./moves.ts";
import { recoveries } from "./recovery.ts";
import { statusLabels, type Settings, type TimeStep } from "./settings.ts";
import { isoDate, percent } from "./values.ts";

const CAUSES = ["size", "lateness", "loans", "moves", "recoveries"] as const;
const MEASURES = ["cash", "net_loss", "provision"] as const;
export type CauseId = (typeof CAUSES)[number];
export type ChangeMeasure = (typeof MEASURES)[number];
type Later = Exclude<CauseId, "size" | "lateness">;

/** For a cause that makes the number larger, and for one that makes it smaller. */
const CASH_WORDS: Record<Later, [string, string]> = {
  loans: ["The payments planned now are larger", "The payments planned now are smaller"],
  moves: ["Loans now pay or pay off early more often", "Loans now pay or pay off early less often"],
  recoveries: ["More money comes back from failed loans", "Less money comes back from failed loans"],
};
const LOSS_WORDS: Record<Later, [string, string]> = {
  loans: [
    "The loans are riskier than before, by their rate, age, time left or past",
    "The loans are safer than before, by their rate, age, time left or past",
  ],
  moves: ["Loans now get worse more often", "Loans now get worse less often"],
  recoveries: ["Less money comes back from failed loans", "More money comes back from failed loans"],
};

export interface Cause {
  id: CauseId;
  amount: number;
  text: string;
}

export interface Explained {
  from: string;
  to: string;
  time_step: TimeStep;
  steps: number;
  changes: { measure: ChangeMeasure; before: number; now: number; causes: Cause[] }[];
}

/** Each measure for the loans of each open status, and for loans that failed before. */
interface Flows {
  byStatus: Record<ChangeMeasure, number[]>;
  old: Record<ChangeMeasure, number>;
}

const totalOf = (flows: Flows, name: ChangeMeasure): number => sum(flows.byStatus[name]) + flows.old[name];

/** The same forecast parts, with only the open loans of one status. */
function only(learned: Learned, place: number): Learned {
  const { book, fitted, open } = learned;
  const here = open.flatMap((_, i) => (book.status[i] === place ? [i] : []));
  const take = (list: Float64Array): Float64Array => Float64Array.from(here, (i) => list[i] ?? 0);
  let mine = fitted;
  if (fitted) {
    const { parts } = fitted.byLoan;
    const loan = new Float64Array(here.length * SIZE);
    here.forEach((from, to) => {
      loan.set(parts.loan.subarray(from * SIZE, (from + 1) * SIZE), to * SIZE);
    });
    const group = Int32Array.from(here, (i) => parts.group[i] ?? 0);
    mine = { ...fitted, byLoan: new LoanMoves({ ...parts, count: here.length, loan, group }) };
  }
  return {
    ...learned,
    open: here.map((i) => open[i] ?? 0),
    book: {
      count: here.length,
      balance: take(book.balance),
      rate: take(book.rate),
      payment: take(book.payment),
      stepsLeft: take(book.stepsLeft),
      status: take(book.status),
    },
    fitted: mine,
    old: [],
  };
}

/** Cash and net loss of the base scenario, and the weighted provision. */
async function flowsOf(learned: Learned, loans: Loans, settings: Settings): Promise<Flows> {
  const { steps, scenarios } = settings;
  const [base] = scenarios;
  if (!base) throw new ForecastError("The settings have no scenario.");
  const zeros = (): number[] => new Array<number>(OPEN).fill(0);
  const byStatus = { cash: zeros(), net_loss: zeros(), provision: zeros() };
  for (let place = 0; place < OPEN; place++) {
    const mine = only(learned, place);
    if (!mine.open.length) continue;
    const [flows] = await runScenarios(mine, [base], settings, steps);
    if (!flows) continue;
    const [totals, back] = flows;
    byStatus.cash[place] = sum(totals.principal) + sum(totals.interest) + sum(back);
    byStatus.net_loss[place] = sum(totals.defaults) - sum(back);
  }
  const detail = await makeProvision(learned, loans, settings);
  let oldLoss = 0;
  scenarios.forEach(({ weight }, k) => {
    detail.byScenario[k]?.forEach((loss, i) => {
      const place = learned.book.status[i] ?? 0;
      byStatus.provision[place] = (byStatus.provision[place] ?? 0) + weight * loss;
    });
    oldLoss += weight * sum(detail.oldByScenario[k] ?? []);
  });
  // The curve of the base scenario, for loans that failed before.
  const changed = learned.recovery.curve.map((share) => share * (1 + base.recovery_change));
  const most = Math.max(1, sum(changed));
  const curve = changed.map((share) => share / most);
  const came = sum(recoveries(curve, new Array<number>(steps).fill(0), learned.old));
  return { byStatus, old: { cash: came, net_loss: -came, provision: oldLoss } };
}

function owedBy({ book }: Learned): number[] {
  const owed = new Array<number>(OPEN).fill(0);
  book.balance.forEach((balance, i) => {
    const place = book.status[i] ?? 0;
    owed[place] = (owed[place] ?? 0) + balance;
  });
  return owed;
}

/** The change of each measure, with its causes. The largest cause comes first. */
export async function explainChange(now: CheckedLoans, before: CheckedLoans): Promise<Explained> {
  if (!now.loans || !before.loans || now.reportDate === null || before.reportDate === null) {
    throw new ForecastError("A loan file has a problem that must be fixed first.");
  }
  if (before.reportDate >= now.reportDate) {
    throw new ForecastError("The earlier file must have an earlier report date.");
  }
  const { settings } = now;
  const [old, newest] = [await learn(before.loans, settings), await learn(now.loans, settings)];
  if (!old.open.length || !newest.open.length) {
    throw new ForecastError("There are no open loans on one of the two dates.");
  }
  // The new loans, if they moved, paid and failed like the loans of the earlier month.
  let fitted = newest.fitted;
  if (fitted && old.fitted) {
    const { change } = old.fitted.byLoan.parts;
    fitted = { ...fitted, byLoan: new LoanMoves({ ...fitted.byLoan.parts, change }) };
  }
  const asBefore: Learned = { ...newest, moves: old.moves, fitted, recovery: old.recovery, old: old.old };
  const first = await flowsOf(old, before.loans, settings);
  const middle = await flowsOf(asBefore, now.loans, settings);
  const moved = await flowsOf({ ...newest, recovery: old.recovery, old: old.old }, now.loans, settings);
  const last = await flowsOf(newest, now.loans, settings);
  const [was, owed] = [owedBy(old), owedBy(newest)];
  const labels = Object.values(statusLabels(settings)).map((label) => label.replace("On time", "on time"));
  const changes = MEASURES.map((measure) => {
    const mine = first.byStatus[measure];
    // What each 1 owed gave before. A group that was empty gives what it gives now.
    const rate = mine.map((value, i) =>
      (was[i] ?? 0) > 0
        ? value / Math.max(was[i] ?? 0, 1e-9)
        : (middle.byStatus[measure][i] ?? 0) / Math.max(owed[i] ?? 0, 1e-9),
    );
    const points = [
      totalOf(first, measure),
      (sum(mine) * sum(owed)) / sum(was) + first.old[measure],
      sum(rate.map((value, i) => value * (owed[i] ?? 0))) + first.old[measure],
      totalOf(middle, measure),
      totalOf(moved, measure),
      totalOf(last, measure),
    ];
    const all = CAUSES.map((id, i): Cause => {
      const amount = (points[i + 1] ?? 0) - (points[i] ?? 0);
      return { id, amount, text: textOf(measure, id, amount, was, owed, rate, labels) };
    });
    // In whole cents, so that a rounding error is never a cause or decides the order.
    const cents = ({ amount }: Cause): number => Math.round(Math.abs(amount) * 100);
    const causes = all.filter((cause) => cents(cause) > 0).sort((a, b) => cents(b) - cents(a));
    return { measure, before: points[0] ?? 0, now: points.at(-1) ?? 0, causes };
  });
  return { from: before.reportDate, to: now.reportDate, time_step: settings.time_step, steps: settings.steps, changes };
}

/** Compare the newest snapshot of a file with the one before it. */
export async function explainLastStep(checked: CheckedLoans): Promise<Explained> {
  const { loans } = checked;
  if (!loans) throw new ForecastError("The loan file has a problem that must be fixed first.");
  let latest = -Infinity;
  for (let i = 0; i < loans.count; i++) {
    if ((loans.period[i] ?? 0) < 0) latest = Math.max(latest, loans.date[i] ?? -Infinity);
  }
  if (latest === -Infinity) {
    throw new ForecastError("The file has only one snapshot, so there is nothing to compare.");
  }
  return explainChange(checked, checked.asOf(isoDate(latest)));
}

function textOf(
  measure: ChangeMeasure,
  cause: CauseId,
  amount: number,
  was: number[],
  now: number[],
  rate: number[],
  labels: string[],
): string {
  if (cause === "size") {
    const grown = sum(now) / sum(was) - 1;
    const [word, sign] = grown < 0 ? ["Less", "-"] : ["More", "+"];
    return `${word} money is owed by open loans (${sign}${percent(Math.abs(grown), 1)}).`;
  }
  if (cause === "lateness") {
    // The group that did the most to change the number.
    const before = was.map((value) => value / sum(was));
    const after = now.map((value) => value / sum(now));
    const usual = sum(rate.map((value, i) => value * (before[i] ?? 0)));
    const effect = rate.map((value, i) => {
      const change = ((after[i] ?? 0) - (before[i] ?? 0)) * (value - usual) * (amount >= 0 ? 1 : -1);
      return Math.round(change * 1e12) / 1e12;
    });
    const group = effect.indexOf(Math.max(...effect));
    return (
      `Of the money owed, ${percent(after[group] ?? 0, 1)} is ${labels[group] ?? ""}. ` +
      `It was ${percent(before[group] ?? 0, 1)}.`
    );
  }
  const words = measure === "cash" ? CASH_WORDS : LOSS_WORDS;
  return `${words[cause][amount < 0 ? 1 : 0]}.`;
}
