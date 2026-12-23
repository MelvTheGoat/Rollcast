// The heavy work of a forecast, cut into pieces that can run side by side.
//
// A piece holds everything it needs, so it can be sent to another worker. Without helpers, the
// pieces simply run one after the other.

import { LoanMoves, loadModel, type ModelId, type Parts } from "./builtIn.ts";
import type { Matrix } from "./moves.ts";
import { project, type Book, type Totals } from "./project.ts";
import { expectedLoss } from "./provision.ts";
import type { Settings } from "./settings.ts";

/** Score loans with one part of a built-in model. */
export interface ScoreTask {
  kind: "score";
  model: ModelId;
  part: "loan" | "time";
  facts: Float32Array;
  wanted: Int32Array;
}

/** One way the economy can go. */
export interface Economy {
  /** For each step, what is added to the scores of getting worse. */
  worse: number[];
  payoffChange: number;
}

/** Some loans, with all that is needed to look ahead. */
export interface Ahead {
  book: Book;
  parts: Parts;
  payments: Matrix;
}

/** Add up the money of some loans for each step, in each economy. */
export interface MoneyTask extends Ahead {
  kind: "money";
  economies: Economy[];
}

/** The loss to expect on each of some loans, in each economy. */
export interface LossTask extends Ahead {
  kind: "loss";
  economies: (Economy & { curve: number[] })[];
  settings: Settings;
  stage: number[];
}

export type Task = ScoreTask | MoneyTask | LossTask;
export type Answer<T extends Task> = T extends ScoreTask
  ? Float64Array
  : T extends MoneyTask
    ? Totals[]
    : Float64Array[];

export function doTask(task: Task): Answer<ScoreTask> | Answer<MoneyTask> | Answer<LossTask> {
  if (task.kind === "score") return loadModel(task.model)[task.part].scores(task.facts, task.wanted);
  const { book, payments } = task;
  const loans = new LoanMoves(task.parts);
  if (task.kind === "money") {
    return task.economies.map((way) => project(book, loans.inEconomy(way.worse, way.payoffChange), payments));
  }
  return task.economies.map((way) =>
    expectedLoss(book, loans.inEconomy(way.worse, way.payoffChange), payments, way.curve, task.settings, task.stage),
  );
}

/** Someone who does one task. */
export type Helper = (task: Task) => Promise<ReturnType<typeof doTask>>;
const alone: Helper = (task) => Promise.resolve(doTask(task));
let helpers: Helper[] = [alone];

/** From now on, share the work with these helpers. */
export function setHelpers(list: Helper[]): void {
  helpers = list.length ? list : [alone];
}

/** Do all tasks. Each helper takes the next one when it is done with the last. A task is only made
 * when a helper is ready for it, so the copies never fill the memory. */
export async function runTasks<T extends Task>(tasks: (() => T)[]): Promise<Answer<T>[]> {
  const answers = new Array<Answer<T>>(tasks.length);
  let next = 0;
  // One piece is not worth sending.
  const team = tasks.length > 1 ? helpers : [alone];
  const work = async (helper: Helper): Promise<void> => {
    while (next < tasks.length) {
      const place = next++;
      answers[place] = (await helper((tasks[place] as () => T)())) as Answer<T>;
    }
  };
  await Promise.all(team.map(work));
  return answers;
}

/** Cut a number of loans into pieces, as pairs of the first place and the one after the last. */
export function inPieces(count: number, size: number): [number, number][] {
  return Array.from({ length: Math.ceil(count / size) }, (_, k) => [k * size, Math.min(count, (k + 1) * size)]);
}
