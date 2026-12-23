// @vitest-environment node
// The same examples that the Python engine must pass, from tests/cases.

import { describe, expect, test } from "vitest";
import engineCases from "../../../tests/cases/engine.json" with { type: "json" };
import loanCases from "../../../tests/cases/loans.json" with { type: "json" };
import resultCase from "../../../tests/cases/result.json" with { type: "json" };
import valueCases from "../../../tests/cases/values.json" with { type: "json" };
import { unemploymentPath } from "./economy.ts";
import { makeBacktest, stepDates } from "./forecast.ts";
import { checkLoans, type CheckedLoans } from "./loans.ts";
import { guessMapping } from "./mapping.ts";
import { keepOrder, learnMoves, plannedPayments, sameForAll } from "./moves.ts";
import { project, type Book } from "./project.ts";
import { expectedLoss, oldDefaultLosses } from "./provision.ts";
import { randomNumbers } from "./ranges.ts";
import { readTable } from "./reader.ts";
import { recoveries } from "./recovery.ts";
import { defaultSettings, mergeSettings, type TimeStep } from "./settings.ts";
import { checkById, checks, schemaProblems, statuses } from "./spec.ts";
import { percent, cleanText, isoDate, readDate, readDaysLate, readNumber } from "./values.ts";

async function check(text: string, reportDate: string | null = null): Promise<CheckedLoans> {
  const table = await readTable(new Blob([text]), "case.csv");
  const { mapping, dateOrderUnclear } = guessMapping(table);
  return checkLoans(table, mapping, { reportDate, dateOrderUnclear });
}

function close(found: unknown, wanted: unknown): void {
  const [a, b] = [[found].flat(3), [wanted].flat(3)] as [number[], number[]];
  expect(a).toHaveLength(b.length);
  a.forEach((value, i) => {
    expect(value).toBeCloseTo(b[i] ?? Number.NaN, 7);
  });
}

type Loan = Record<"balance" | "rate" | "payment" | "steps_left" | "status", number>;
const bookOf = (loans: Loan[]): Book => {
  const take = (name: keyof Loan): Float64Array => Float64Array.from(loans, (loan) => loan[name]);
  return {
    count: loans.length,
    balance: take("balance"),
    rate: take("rate"),
    payment: take("payment"),
    stepsLeft: take("steps_left"),
    status: take("status"),
  };
};

type Pair = [text: string, wanted: string | number | null];

describe("values", () => {
  const read = <T>(text: string, reader: (text: string) => T | null): T | null => {
    const clean = cleanText(text);
    return clean === null ? null : reader(clean);
  };
  for (const { decimal_mark: mark, cases } of valueCases.number) {
    test.each(cases as Pair[])(`number %s with ${mark}`, (text, wanted) => {
      expect(read(text, (t) => readNumber(t, mark))).toBe(wanted);
    });
  }
  for (const { date_order: order, cases } of valueCases.date) {
    test.each(cases as Pair[])(`date %s with ${order}`, (text, wanted) => {
      const day = read(text, (t) => readDate(t, order === "day_first"));
      expect(day === null ? null : isoDate(day)).toBe(wanted);
    });
  }
  for (const { decimal_mark: mark, cases } of valueCases.days_late) {
    test.each(cases as Pair[])("days late %s", (text, wanted) => {
      expect(read(text, (t) => readDaysLate(t, mark))).toBe(wanted);
    });
  }
});

interface LoanCase {
  name: string;
  text: string;
  problems: [string, number, number[]][];
  loans?: Record<string, string | number | null>[];
  report_date?: string;
  time_step?: string;
}

describe("loan files", () => {
  test.each(loanCases as unknown as LoanCase[])("$name", async (item) => {
    const checked = await check(item.text, item.report_date);
    const order = checks.map((one) => one.id);
    const wanted = item.problems.toSorted((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
    expect(checked.problems.map((p) => [p.check, p.count, p.rows])).toEqual(wanted);
    if (wanted.some(([id]) => checkById.get(id)?.level === "stop")) {
      expect(checked.loans).toBeNull();
      return;
    }
    const { loans } = checked;
    if (!loans) throw new Error("the loans are missing");
    expect(checked.settings.time_step).toBe(item.time_step ?? "month");
    if (!item.loans) return;
    expect(loans.count).toBe(item.loans.length);
    item.loans.forEach((row, i) => {
      for (const [name, value] of Object.entries(row)) {
        const number = loans.numbers[name]?.[i];
        const found =
          name === "loan_id"
            ? loans.ids[loans.loan[i] ?? -1]
            : name === "status"
              ? statuses[loans.status[i] ?? -1]?.id
              : name === "next_status"
                ? (statuses[loans.next[i] ?? -1]?.id ?? null)
                : name === "period"
                  ? loans.period[i]
                  : name === "__row"
                    ? loans.row[i]
                    : number === undefined || Number.isNaN(number)
                      ? null
                      : typeof value === "string"
                        ? isoDate(number)
                        : number;
        if (typeof value === "number") expect(found, name).toBeCloseTo(value, 5);
        else expect(found, name).toBe(value);
      }
    });
  });
});

describe("engine", () => {
  test.each(engineCases.projection)("$name", (item) => {
    const tables = new Array<number[][]>(item.steps).fill(item.chance);
    const totals = project(bookOf(item.loans), sameForAll(tables), item.payments);
    close(totals.principal, item.expected.principal);
    close(totals.interest, item.expected.interest);
    close(totals.defaults, item.expected.defaults);
    close(totals.defaultCount, item.expected.default_count);
    close(totals.balance, item.expected.balance);
  });
  test.each(engineCases.recoveries)("$name", (item) => {
    close(recoveries(item.curve, item.defaults, item.old), item.expected);
  });
  test.each(engineCases.expected_loss)("$name", (item) => {
    const settings = mergeSettings({ provision: { discount: item.discount as "none" | "loan_rate" } });
    const tables = new Array<number[][]>(item.steps).fill(item.chance);
    for (const [stage, expected] of [[1, item.early], [2, item.lifetime]] as const) {
      const loss = expectedLoss(bookOf([item.loan]), sameForAll(tables), item.payments, item.curve, settings, [stage]);
      close([...loss], expected);
    }
  });
  test.each(engineCases.old_default_loss)("$name", (item) => {
    close(oldDefaultLosses(item.old, item.curve, item.discount), item.expected);
  });
  test.each(engineCases.moves)("$name", async (item) => {
    const { loans, settings } = await check(item.text);
    if (!loans) throw new Error("the loans are missing");
    const moves = learnMoves(loans, settings);
    expect(moves.seen.slice(0, item.seen.length)).toEqual(item.seen);
    close(moves.chance.slice(0, item.chance.length), item.chance);
    close(moves.ownWeight, item.own_weight);
  });
  test.each(engineCases.keep_order)("$name", (item) => {
    close(keepOrder(item.chance, item.weights), item.expected);
  });
  test.each(engineCases.unemployment_path)("$name", (item) => {
    const path = unemploymentPath(item.peak, item.steps, item.time_step as TimeStep);
    for (const [step, value] of Object.entries(item.at)) close(path[Number(step) - 1], value);
  });
  test.each(engineCases.planned_payments)("$name", (item) => {
    close(plannedPayments(defaultSettings(item.time_step as TimeStep)), item.expected);
  });
  test.each(engineCases.random_numbers)("$name", (item) => {
    const next = randomNumbers(item.seed);
    expect(item.expected.map(() => next())).toEqual(item.expected);
  });
  test.each(engineCases.backtest)("$name", async (item) => {
    const [found, note] = await makeBacktest(await check(item.text));
    expect(note).toBeNull();
    const rows = (found?.rows ?? []).filter((row) => row.measure === item.measure);
    close(rows.map((row) => row.actual), item.actual);
    close(rows.map((row) => row.simple_method), item.simple_method);
  });
  test.each(engineCases.percent)("$share is $expected", (item) => {
    expect(percent(item.share, item.places)).toBe(item.expected);
  });
  test.each(engineCases.step_dates)("steps from $start", (item) => {
    expect(stepDates(item.start, item.steps, item.time_step as TimeStep)).toEqual(item.expected);
  });
});

test("the example result follows the shared format", () => {
  expect(schemaProblems("result", resultCase)).toEqual([]);
  expect(schemaProblems("result", { ...resultCase, case: "odd" })).toEqual([
    "case: must be one of no_history, some_history, full_history",
  ]);
});
