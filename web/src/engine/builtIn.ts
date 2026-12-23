// Use a model that was trained on public loans, and fit it to the user's own loans.
//
// The model gives each loan a score for each move. A score has three parts that are added up: the
// facts of the loan, time, and the user's own past. The first part never changes, so a loan is
// scored once. A worse economy adds to the scores of the moves that go further behind.

import carLoans from "../../../src/rollcast/models/car_loans.json" with { type: "json" };
import smallBusiness from "../../../src/rollcast/models/small_business.json" with { type: "json" };
import { inPieces, runTasks, type ScoreTask } from "./crew.ts";
import type { Loans } from "./loans.ts";
import { median } from "./mapping.ts";
import { DEFAULT, OPEN, PAID_OFF, add, cell, matrix, sum, zeros, type Matrix, type Moving } from "./moves.ts";
import { STEPS_IN_YEAR, type Settings } from "./settings.ts";
import { engine } from "./spec.ts";
import { STATUSES, Trees } from "./trees.ts";
import { dayParts } from "./values.ts";

const AHEAD = 12;
const SCORES = [300, 850] as const;
/** Places for one loan: 5 open statuses by 7 next statuses. */
export const SIZE = OPEN * STATUSES;

const at = (list: ArrayLike<number> | undefined, i: number): number => list?.[i] ?? Number.NaN;
const isKnown = (value: number): boolean => !Number.isNaN(value);

export interface BuiltIn {
  id: ModelId;
  name: string;
  learnedFrom: string;
  loan: Trees;
  time: Trees;
  payments: Matrix;
  recovery: number[];
  words: Set<string>;
}

const files = { car_loans: carLoans, small_business: smallBusiness };
export type ModelId = keyof typeof files;
const loaded = new Map<ModelId, BuiltIn>();

/** Read a model that ships with Rollcast. It is read once. */
export function loadModel(id: ModelId): BuiltIn {
  let model = loaded.get(id);
  if (!model) {
    const file = files[id];
    model = {
      id,
      name: file.name,
      learnedFrom: file.learned_from,
      loan: new Trees(file.loan, "status"),
      time: new Trees(file.time, "status_for_time"),
      payments: file.payments,
      recovery: file.recovery,
      words: new Set(file.words),
    };
    loaded.set(id, model);
  }
  return model;
}

/** Typed moves and weekly loans do without a built-in model. */
export const hasModel = (settings: Settings): boolean =>
  settings.built_in_model !== "none" && settings.typed_moves === null && settings.time_step === "month";

/** The model for this book. */
export function chooseModel(settings: Settings, loans: Loans, open: number[]): BuiltIn | null {
  const wanted = settings.built_in_model;
  if (wanted === "none" || !hasModel(settings)) return null;
  if (wanted !== "auto") return loadModel(wanted);
  const [cars, business] = [loadModel("car_loans"), loadModel("small_business")];
  return !isSameKind(cars, loans, open) && isSameKind(business, loans, open) ? business : cars;
}

/** True if most loans are of the kind that the model learned from. */
export function isSameKind(model: BuiltIn, loans: Loans, open: number[]): boolean {
  const { codes, words } = loans.texts.product_type ?? { codes: [], words: [] };
  const fits = words.map((name) => name.toLowerCase().split(/[^a-z]+/).some((word) => model.words.has(word)));
  const known = open.map((i) => at(codes, i)).filter((code) => code >= 0);
  return 2 * known.filter((code) => fits[code]).length > known.length;
}

/** The facts of one row of the file. NaN means "empty". */
export type Facts = Record<string, number>;

/** Works out the facts that the model uses. They use the row and the ones before it. */
export function factReader(loans: Loans): (i: number) => Facts {
  const numbers = loans.numbers;
  const scores = [...(numbers.credit_score ?? [])].filter(isKnown);
  const isUsual = scores.length > 0 && scores.every((score) => score >= SCORES[0] && score <= SCORES[1]);
  return (i) => {
    let [worst3, worst12, late12, months] = [0, 0, 0, 0];
    let [paid, due, extended] = [Number.NaN, Number.NaN, Number.NaN];
    for (let k = i; k > i - AHEAD && k >= 0 && loans.loan[k] === loans.loan[i]; k--) {
      const place = at(loans.status, k);
      const amount = at(numbers.amount_paid, k);
      const more = at(numbers.payments_extended, k);
      if (months < 3) {
        worst3 = Math.max(worst3, place);
        if (isKnown(amount)) {
          paid = (isKnown(paid) ? paid : 0) + amount;
          due = (isKnown(due) ? due : 0) + at(numbers.scheduled_payment, k);
        }
      }
      worst12 = Math.max(worst12, place);
      if (place > 0) late12++;
      if (isKnown(more)) extended = (isKnown(extended) ? extended : 0) + more;
      months++;
    }
    const [year, month] = dayParts(at(loans.date, i));
    const start = at(numbers.start_date, i);
    const [startYear, startMonth] = isKnown(start) ? dayParts(start) : [Number.NaN, Number.NaN];
    const age = Math.max(0, (year - startYear) * 12 + month - startMonth);
    const amount = at(numbers.original_amount, i) > 0 ? at(numbers.original_amount, i) : Number.NaN;
    const value = at(numbers.collateral_value, i) > 0 ? at(numbers.collateral_value, i) : Number.NaN;
    const left = at(numbers.steps_left, i);
    return {
      month,
      score: isUsual ? at(numbers.credit_score, i) : Number.NaN,
      rate: at(numbers.interest_rate, i),
      age,
      months_left: left,
      term: age + left,
      loan_to_value: Math.min(Math.max(amount / value, 0), 5),
      payment_share: at(numbers.scheduled_payment, i) / amount,
      balance_share: at(numbers.balance, i) / amount,
      worst_3: worst3,
      worst_12: worst12,
      late_months_12: late12,
      paid_share_3: due > 0 ? Math.min(Math.max(paid / due, 0), 3) : Number.NaN,
      extended_12: extended,
      status_at_date: at(loans.status, i),
      months_known: months,
    };
  };
}

/** The facts that change with time, for the move that starts this many months later. */
function inMonths(facts: Facts, ahead: number, longest = Infinity): Facts {
  return {
    age: Math.min((facts.age ?? Number.NaN) + ahead, longest),
    months_left: Math.min(Math.max((facts.months_left ?? 0) - ahead, 0), longest),
    months_ahead: Math.min(ahead, AHEAD - 1),
    season: (((facts.month ?? 1) + ahead) % 12) + 1,
  };
}

/** The facts of many loans in a row, in the order that the trees expect. */
function listed(trees: Trees, facts: Facts[]): Float32Array {
  const list = new Float32Array(facts.length * trees.facts.length);
  let place = 0;
  for (const mine of facts) for (const name of trees.facts) list[place++] = mine[name] ?? Number.NaN;
  return list;
}

/** Turn 7 scores into chances that add up to 1. */
export function chances(scores: ArrayLike<number>): number[] {
  const list = Array.from(scores);
  const top = Math.max(...list);
  const raised = list.map((score) => Math.exp(score - top));
  const total = sum(raised);
  return raised.map((value) => value / total);
}

/** One move that really happened, with the scores that the model gave it. */
export interface Seen {
  scores: ArrayLike<number>;
  from: number;
  to: number;
  weight: number;
}

/**
 * What to add to the scores so that the model fits moves that really happened. What we aim for
 * lies between the real counts and the model. More loans mean more weight on the real counts.
 */
export function ownPast(moves: Seen[]): Matrix {
  const pull = engine.built_in_weight;
  const real = zeros(OPEN, STATUSES);
  for (const { from, to, weight } of moves) add(real, from, to, weight);
  const count = real.map(sum);
  const change = zeros(OPEN, STATUSES);
  const expected = (): Matrix => {
    const sums = matrix(OPEN, STATUSES, () => 1e-9);
    for (const { scores, from, weight } of moves) {
      const extra = change[from] ?? [];
      chances(Array.from(scores, (score, j) => score + (extra[j] ?? 0))).forEach((chance, j) => {
        add(sums, from, j, chance * weight);
      });
    }
    return sums;
  };
  const start = expected();
  const totals = start.map(sum);
  const aim = matrix(OPEN, STATUSES, (i, j) => {
    const [mine, share] = [count[i] ?? 0, cell(start, i, j) / (totals[i] ?? 1)];
    return ((cell(real, i, j) + pull * share) * Math.max(mine, 1e-9)) / (mine + pull) + 1e-12;
  });
  for (let round = 0; round < 6; round++) {
    const now = expected();
    change.forEach((row, i) => {
      row.forEach((value, j) => {
        row[j] = value + Math.log(cell(aim, i, j) / cell(now, i, j));
      });
      const goal = aim[i] ?? [];
      const middle = sum(row.map((value, j) => value * (goal[j] ?? 0))) / sum(goal);
      row.forEach((value, j) => {
        row[j] = value - middle;
      });
    });
  }
  return change.map((row, i) => row.map((value) => (count[i] ? Math.min(Math.max(value, -6), 6) : 0)));
}

/** From the safest next status to the worst one. */
const ORDER = [PAID_OFF, 0, 1, 2, 3, 4, DEFAULT];

/** What the chances of the loans are made of. All parts are factors that are multiplied. */
export interface Parts {
  count: number;
  /** For each loan, 35 factors. */
  loan: Float64Array;
  /** For each kind of month, 35 factors. */
  time: Float64Array;
  /** The kinds of month of each group of loans, one after the other. */
  kinds: Int32Array;
  /** The number of steps that each group has in "kinds". */
  steps: number;
  /** For each loan, its group. */
  group: Int32Array;
  /** What the user's own past adds to the scores. */
  change: Matrix;
}

/** The parts of some of the loans, with only the months that they need. */
export function partsOf(all: Parts, from: number, to: number, steps: number): Parts {
  const groups = new Map<number, number>();
  const group = all.group.slice(from, to).map((old) => {
    if (!groups.has(old)) groups.set(old, groups.size);
    return groups.get(old) as number;
  });
  const months = new Map<number, number>();
  const kinds = new Int32Array(groups.size * steps);
  for (const [old, mine] of groups) {
    for (let step = 0; step < steps; step++) {
      const kind = all.kinds[old * all.steps + step] as number;
      if (!months.has(kind)) months.set(kind, months.size);
      kinds[mine * steps + step] = months.get(kind) as number;
    }
  }
  const time = new Float64Array(months.size * SIZE);
  for (const [old, mine] of months) time.set(all.time.subarray(old * SIZE, (old + 1) * SIZE), mine * SIZE);
  return { count: to - from, loan: all.loan.slice(from * SIZE, to * SIZE), time, kinds, steps, group, change: all.change };
}

/** The kind of month of a loan in one step. */
export const kindOf = ({ kinds, steps, group }: Parts, loan: number, step: number): number =>
  kinds[(group[loan] as number) * steps + step] as number;

/** The chances of each open loan, ready to look ahead. */
export class LoanMoves {
  readonly parts: Parts;
  private readonly above = new Float64Array(STATUSES);

  constructor(parts: Parts) {
    this.parts = parts;
  }

  /** "worse" holds, for each step, what is added to the scores of getting worse. */
  inEconomy(worse: number[], payoffChange: number): Moving {
    const factors = worse.map((push) =>
      Float64Array.from({ length: SIZE }, (_, k) => {
        const [i, j] = [Math.floor(k / STATUSES), k % STATUSES];
        const isBehind = j > i && j !== PAID_OFF;
        const factor = Math.exp(cell(this.parts.change, i, j) + (isBehind ? push : 0));
        return j === PAID_OFF ? factor * Math.max(0, 1 + payoffChange) : factor;
      }),
    );
    // One list that is filled again for each loan and step.
    const moves = new Float64Array(SIZE);
    return {
      steps: worse.length,
      at: (step, loan) => {
        this.fill(moves, loan, step, factors[step] as Float64Array);
        return moves;
      },
    };
  }

  /** The chances of one loan in one step. A later status is never safer than a less late one. */
  private fill(out: Float64Array, loan: number, step: number, factors: Float64Array): void {
    const { loan: loans, time } = this.parts;
    const above = this.above;
    const mine = loan * SIZE;
    const kind = kindOf(this.parts, loan, step) * SIZE;
    for (let i = 0; i < OPEN; i++) {
      const row = i * STATUSES;
      let total = 0;
      for (let k = row; k < row + STATUSES; k++) {
        const value = (loans[mine + k] as number) * (time[kind + k] as number) * (factors[k] as number);
        out[k] = value;
        total += value;
      }
      // "atLeast" is the chance of this status or a worse one.
      let [atLeast, after] = [0, 0];
      for (let place = STATUSES - 1; place >= 0; place--) {
        const k = row + (ORDER[place] as number);
        atLeast += (out[k] as number) / total;
        const before = i ? (above[place] as number) : 0;
        const kept = place === 0 ? 1 : atLeast > before ? atLeast : before;
        above[place] = kept;
        out[k] = kept > after ? kept - after : 0;
        after = kept;
      }
    }
  }

  /** The average table for the first step. An empty status uses all loans. */
  average(status: ArrayLike<number>): Matrix {
    const moving = this.inEconomy([0], 0);
    const [mine, all] = [zeros(OPEN, STATUSES), zeros(OPEN, STATUSES)];
    const counts = new Array<number>(OPEN).fill(0);
    for (let loan = 0; loan < this.parts.count; loan++) {
      const chance = moving.at(0, loan);
      const place = at(status, loan);
      counts[place] = (counts[place] ?? 0) + 1;
      chance.forEach((value, k) => {
        const i = Math.floor(k / STATUSES);
        add(all, i, k % STATUSES, value);
        if (i === place) add(mine, i, k % STATUSES, value);
      });
    }
    return matrix(OPEN, STATUSES, (i, j) =>
      counts[i] ? cell(mine, i, j) / (counts[i] ?? 1) : cell(all, i, j) / this.parts.count,
    );
  }
}

/** Turn scores into factors. The largest one in each row of 7 is 1. */
function toFactors(scores: Float64Array): Float64Array {
  for (let row = 0; row < scores.length; row += STATUSES) {
    let top = -Infinity;
    for (let k = row; k < row + STATUSES; k++) top = Math.max(top, scores[k] as number);
    for (let k = row; k < row + STATUSES; k++) scores[k] = Math.exp((scores[k] as number) - top);
  }
  return scores;
}

/** Earlier rows to learn from: all late loans, and an even selection of the ones on time. */
function rowsToLearnFrom(loans: Loans): { rows: number[]; weight: (i: number) => number } {
  const { balance, interest_rate: rate, scheduled_payment: payment, steps_left: left } = loans.numbers;
  const [quiet, late]: [number[], number[]] = [[], []];
  for (let i = 0; i < loans.count; i++) {
    const place = at(loans.status, i);
    if (place >= OPEN || at(loans.next, i) < 0 || at(loans.period, i) < -engine.built_in_months) continue;
    const due = at(balance, i) * (1 + at(rate, i) / STEPS_IN_YEAR.month);
    if (at(left, i) <= 1 || due <= 1.01 * at(payment, i)) continue;
    (place ? late : quiet).push(i);
  }
  const every = Math.max(1, Math.ceil(quiet.length / engine.built_in_rows));
  const kept = quiet.filter((_, k) => k % every === 0);
  const share = quiet.length / Math.max(1, kept.length);
  return { rows: [...late, ...kept], weight: (i) => (at(loans.status, i) ? 1 : share) };
}

/** Score the open loans and fit the model to the moves in the file. */
export async function fitModel(
  model: BuiltIn,
  loans: Loans,
  open: number[],
  steps: number,
): Promise<{ byLoan: LoanMoves; facts: Facts[] }> {
  const read = factReader(loans);
  const { rows, weight } = rowsToLearnFrom(loans);
  const earlier = rows.map(read);
  const before = rows.map((i) => at(loans.status, i));
  const wanted = Int32Array.from(before, (status) => 1 << status);
  const facts = open.map(read);
  // Loans with the same age and months left are one group. They share their time part.
  const groups = new Map<string, number>();
  const kinds = new Map<string, number>();
  const kindList: number[] = [];
  const timeRows: Facts[] = [];
  const group = Int32Array.from(facts, (mine) => {
    const name = `${mine.month}|${mine.age}|${mine.months_left}`;
    const known = groups.get(name);
    if (known !== undefined) return known;
    for (let step = 0; step < steps; step++) {
      const time = inMonths(mine, step, engine.built_in_longest);
      const key = `${time.age}|${time.months_left}|${time.months_ahead}|${time.season}`;
      let kind = kinds.get(key);
      if (kind === undefined) {
        kinds.set(key, (kind = kinds.size));
        timeRows.push(time);
      }
      kindList.push(kind);
    }
    groups.set(name, groups.size);
    return groups.size - 1;
  });
  const [past, pastTime, loan, time] = await Promise.all([
    scoreAll(model, "loan", listed(model.loan, earlier), wanted),
    scoreAll(model, "time", listed(model.time, earlier.map((mine) => inMonths(mine, 0))), wanted),
    scoreAll(model, "loan", listed(model.loan, facts), open.length),
    scoreAll(model, "time", listed(model.time, timeRows), timeRows.length),
  ]);
  past.forEach((score, k) => {
    past[k] = score + (pastTime[k] as number);
  });
  const seen = rows.map((i, k): Seen => {
    const from = at(before, k);
    const scores = past.subarray(k * SIZE + from * STATUSES, k * SIZE + (from + 1) * STATUSES);
    return { scores, from, to: at(loans.next, i), weight: weight(i) };
  });
  const byLoan = new LoanMoves({
    count: open.length,
    loan: toFactors(loan),
    time: toFactors(time),
    kinds: Int32Array.from(kindList),
    steps,
    group,
    change: ownPast(seen),
  });
  return { byLoan, facts };
}

/** Score many loans, in pieces that can be worked on side by side. */
async function scoreAll(
  model: BuiltIn,
  part: "loan" | "time",
  facts: Float32Array,
  wanted: Int32Array | number,
): Promise<Float64Array> {
  const width = model[part].facts.length;
  const count = typeof wanted === "number" ? wanted : wanted.length;
  const all = (from: number, to: number): Int32Array =>
    typeof wanted === "number" ? new Int32Array(to - from).fill((1 << OPEN) - 1) : wanted.slice(from, to);
  const pieces = inPieces(count, 2000).map(([from, to]) => (): ScoreTask => ({
    kind: "score",
    model: model.id,
    part,
    facts: facts.slice(from * width, to * width),
    wanted: all(from, to),
  }));
  const found = new Float64Array(count * SIZE);
  let place = 0;
  for (const scores of await runTasks(pieces)) {
    found.set(scores, place);
    place += scores.length;
  }
  return found;
}

/** The value of the middle loan, or NaN if no loan has this fact. */
export function middleOf(facts: Facts[], name: string): number {
  return median(facts.map((mine) => mine[name] ?? Number.NaN).filter(isKnown)) ?? Number.NaN;
}
