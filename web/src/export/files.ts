// The files a user can take away: an Excel workbook, CSV files and the settings.

import { GROUP_COLUMNS, splitLate } from "../engine/contact.ts";
import { makeProvision, type Prepared, type Result } from "../engine/forecast.ts";
import { percent } from "../engine/values.ts";
import type { CheckedLoans, Loans } from "../engine/loans.ts";
import { statusLabels } from "../engine/settings.ts";
import { checkById, statuses } from "../engine/spec.ts";
import { columnName, writeXlsx, type Cell, type Sheet } from "./xlsx.ts";

const at = (list: ArrayLike<number> | undefined, i: number): number => list?.[i] ?? Number.NaN;

/** Settings as rows of name and value, such as "provision.style" and "ifrs9". */
function settingRows(value: unknown, path = ""): [string, Cell][] {
  if (value !== null && typeof value === "object") {
    return Object.entries(value).flatMap(([key, inner]) => settingRows(inner, path ? `${path}.${key}` : key));
  }
  const isPlain = typeof value === "number" || typeof value === "string";
  return [[path, isPlain ? value : value === null ? "" : JSON.stringify(value)]];
}

/** The last row of the names on the sheet "Loans". The first loan is on the next row. */
const LOAN_NAMES = 2;

/** Every loan with the loss that counts for it, so each total can be followed. */
async function loanSheet(result: Result, loans: Loans, prepared: Prepared): Promise<Sheet> {
  const { settings } = result;
  const { learned } = prepared;
  const labels = statusLabels(settings);
  const detail = await makeProvision(learned, loans, settings);
  const { scenarios } = settings;
  const firstLoss = 9;
  const lossColumns = scenarios.map((_, k) => columnName(firstLoss + k));
  const formula = (row: number, losses: number[]): Cell => ({
    formula: lossColumns.map((name) => `${name}${row}*${name}$1`).join("+"),
    value: scenarios.reduce((total, scenario, k) => total + scenario.weight * (losses[k] ?? 0), 0),
  });
  const rows: Cell[][] = [
    ["Weight of each scenario", ...new Array<null>(firstLoss - 1).fill(null), ...scenarios.map((s) => s.weight)],
    [
      "Loan ID",
      "Row in your file",
      "Status",
      "Days late",
      "Balance",
      "Interest rate, a year",
      `Payment each ${settings.time_step}`,
      `${settings.time_step === "month" ? "Months" : "Weeks"} left`,
      "Stage",
      ...scenarios.map((s) => `Expected loss, ${s.label}`),
      "Provision",
    ],
  ];
  const push = (i: number, stage: Cell, losses: number[]): void => {
    rows.push([
      loans.ids[at(loans.loan, i)] ?? "",
      at(loans.row, i),
      labels[statuses[at(loans.status, i)]?.id ?? ""] ?? "",
      at(loans.numbers.days_late, i),
      at(loans.numbers.balance, i),
      at(loans.numbers.interest_rate, i),
      at(loans.numbers.scheduled_payment, i),
      at(loans.numbers.steps_left, i),
      stage,
      ...losses,
      formula(rows.length + 1, losses),
    ]);
  };
  const isStaged = settings.provision.style === "ifrs9";
  learned.open.forEach((i, k) => {
    push(i, isStaged ? (detail.stage[k] ?? 1) : "all", detail.byScenario.map((losses) => at(losses, k)));
  });
  learned.old.forEach((loan, k) => {
    if (loan.balance <= 0 || loan.place === undefined) return;
    push(loan.place, isStaged ? 3 : "all", detail.oldByScenario.map((losses) => losses[k] ?? 0));
  });
  return {
    name: "Loans",
    headerRows: LOAN_NAMES,
    columns: [
      { width: 24 },
      { width: 15, style: "number" },
      { width: 22 },
      { width: 10, style: "number" },
      { width: 15, style: "money" },
      { width: 19, style: "percent" },
      { width: 20, style: "money" },
      { width: 12, style: "number" },
      { width: 8, style: "number" },
      ...scenarios.map(() => ({ width: 22, style: "money" as const })),
      { width: 16, style: "money" },
    ],
    rows,
  };
}

function provisionSheet(result: Result, loanSheet: Sheet): Sheet {
  const last = loanSheet.rows.length;
  const losses = columnName(loanSheet.columns.length - 1);
  const range = (name: string): string => `Loans!$${name}$${LOAN_NAMES + 1}:$${name}$${last}`;
  const { groups, total, by_scenario: byScenario, style } = result.provision;
  const names: Record<string, string> = { stage_1: "Stage 1", stage_2: "Stage 2", stage_3: "Stage 3", all: "All loans" };
  const rows: Cell[][] = [["Group", "Stage", "Loans", "Balance", "Provision", "Provision as a share of the balance"]];
  groups.forEach((group, i) => {
    const row = i + 2;
    rows.push([
      names[group.id] ?? group.id,
      group.id === "all" ? "all" : Number(group.id.at(-1)),
      { formula: `COUNTIF(${range("I")},B${row})`, value: group.loans },
      { formula: `SUMIF(${range("I")},B${row},${range("E")})`, value: group.balance },
      { formula: `SUMIF(${range("I")},B${row},${range(losses)})`, value: group.provision },
      { formula: `IF(D${row}=0,0,E${row}/D${row})`, value: group.balance ? group.provision / group.balance : 0 },
    ]);
  });
  const end = groups.length + 1;
  const owed = groups.reduce((sum, group) => sum + group.balance, 0);
  rows.push([
    "Total",
    null,
    { formula: `SUM(C2:C${end})`, value: groups.reduce((sum, group) => sum + group.loans, 0) },
    { formula: `SUM(D2:D${end})`, value: owed },
    { formula: `SUM(E2:E${end})`, value: total },
    { formula: `IF(D${end + 1}=0,0,E${end + 1}/D${end + 1})`, value: owed ? total / owed : 0 },
  ]);
  rows.push([], ["If one scenario had all the weight"]);
  byScenario.forEach((scenario, k) => {
    const label = result.settings.scenarios[k]?.label ?? scenario.id;
    rows.push([label, null, null, null, { formula: `SUM(${range(columnName(9 + k))})`, value: scenario.provision }]);
  });
  rows.push(
    [],
    [
      style === "ifrs9"
        ? "IFRS 9: stage 1 counts loss from loans that fail in the next 12 months. Stages 2 and 3 count the loss over the whole life."
        : "CECL: every loan counts the loss over its whole life.",
    ],
    ["Each loan is on the sheet Loans. Its provision is the loss in each scenario times the weight of that scenario."],
  );
  return {
    name: "Provision",
    columns: [
      { width: 34 },
      { width: 8, style: "number" },
      { width: 12, style: "number" },
      { width: 18, style: "money" },
      { width: 18, style: "money" },
      { width: 34, style: "percent" },
    ],
    rows,
  };
}

function forecastSheet(result: Result): Sheet {
  const rows: Cell[][] = [
    [
      "Scenario",
      "Date",
      "Balance at the start",
      "Principal paid",
      "Interest paid",
      "Recoveries",
      "Total cash",
      "Cash, low end",
      "Cash, high end",
      "Defaults",
      "Number of defaults",
      "Net loss",
      "Net loss, low end",
      "Net loss, high end",
      "Balance at the end",
    ],
  ];
  for (const { id, steps } of result.scenarios) {
    const label = result.settings.scenarios.find((s) => s.id === id)?.label ?? id;
    steps.forEach((step, t) => {
      const row = rows.length + 1;
      const opening = t ? (steps[t - 1]?.balance ?? 0) : result.book.balance;
      rows.push([
        label,
        { day: step.date },
        t ? { formula: `O${row - 1}`, value: opening } : opening,
        step.principal,
        step.interest,
        step.recoveries.value,
        { formula: `D${row}+E${row}+F${row}`, value: step.cash.value },
        step.cash.low,
        step.cash.high,
        step.defaults.value,
        step.default_count,
        { formula: `J${row}-F${row}`, value: step.net_loss.value },
        step.net_loss.low,
        step.net_loss.high,
        { formula: `C${row}-D${row}-J${row}`, value: step.balance },
      ]);
    });
  }
  const money = { width: 18, style: "money" as const };
  return { name: "Forecast", columns: [{ width: 12 }, { width: 12 }, ...new Array<typeof money>(13).fill(money)], rows };
}

function movesSheet(result: Result, prepared: Prepared): Sheet {
  const labels = statusLabels(result.settings);
  const names = result.moves.statuses.map((id) => labels[id] ?? id);
  const block = (title: string, table: (string | number)[][]): Cell[][] => [
    [title],
    ["From, then to", ...names],
    ...table.map((row, i) => [names[i] ?? "", ...row]),
    [],
  ];
  const { chance, seen, own_weight: weight } = result.moves;
  const paid = prepared.learned.moves.payments;
  return {
    name: "Moves",
    headerRows: 0,
    columns: [{ width: 34 }, ...names.map(() => ({ width: 22, style: "number" as const }))],
    rows: [
      ...block(`Chance to move in one ${result.settings.time_step}. Your own loans have ${percent(weight, 1)} of the weight.`, chance),
      ...block("Moves seen in your file", seen),
      ...block("Payments that arrive with each move, as a share of one scheduled payment", paid),
    ],
  };
}

function testSheet(result: Result): Sheet {
  const names = { cash: "Cash", defaults: "Defaults", net_loss: "Net loss" };
  const rows: Cell[][] = [["Date", "What", "Forecast", "Actual", "Error", "Simple method", "Error of the simple method"]];
  for (const row of result.backtest?.rows ?? []) {
    const n = rows.length + 1;
    rows.push([
      { day: row.date },
      names[row.measure],
      row.forecast,
      row.actual,
      { formula: `C${n}-D${n}`, value: row.forecast - row.actual },
      row.simple_method,
      { formula: `F${n}-D${n}`, value: row.simple_method - row.actual },
    ]);
  }
  if (!result.backtest) rows.push(["There is not enough history for this test."]);
  const money = { width: 26, style: "money" as const };
  return { name: "Test on your past", columns: [{ width: 12 }, { width: 12 }, money, money, money, money, money], rows };
}

function lateRows(result: Result): Cell[][] {
  return [
    ["Rank", "Loan ID", "Days late", "Balance", `Money at risk next ${result.settings.time_step}`, "Reason 1", "Reason 2", "Reason 3"],
    ...result.late_loans.map((loan, i) => [
      i + 1,
      loan.loan_id,
      loan.days_late,
      loan.balance,
      loan.at_risk,
      ...[0, 1, 2].map((k) => loan.reasons[k] ?? ""),
    ]),
  ];
}

function problemRows(result: Result): Cell[][] {
  return [
    ["What was found", "What was done", "Column", "How many", "Balance", "Rows in your file, first 100", "Detail"],
    ...result.problems.map((problem) => {
      const check = checkById.get(problem.check);
      return [
        check?.title ?? problem.check,
        check?.action ?? "",
        problem.column ?? "",
        problem.count,
        problem.balance,
        problem.rows.join(", "),
        problem.detail ?? "",
      ];
    }),
  ];
}

function summarySheet(result: Result, provision: Sheet): Sheet {
  const { book, scenarios } = result;
  const total = result.provision.groups.length + 2;
  const base = scenarios[0];
  const from = 2;
  const to = 1 + (base?.steps.length ?? 0);
  const add = (column: string, values: number[]): Cell => ({
    formula: `SUM(Forecast!${column}${from}:${column}${to})`,
    value: values.reduce((a, b) => a + b, 0),
  });
  const steps = base?.steps ?? [];
  const name = result.settings.scenarios[0]?.label ?? "";
  return {
    name: "Summary",
    headerRows: 0,
    columns: [{ width: 52 }, { width: 22, style: "money" }],
    rows: [
      ["Rollcast forecast"],
      ["Report date", { day: book.report_date }],
      ["Currency", book.currency ?? "not given"],
      ["Open loans", book.loans],
      ["Balance of open loans", book.balance],
      ["Balance of loans in default", book.default_balance],
      [],
      [`Next ${steps.length} ${result.settings.time_step}s, scenario ${name}`],
      ["Cash expected", add("G", steps.map((s) => s.cash.value))],
      ["Defaults expected", add("J", steps.map((s) => s.defaults.value))],
      ["Net loss expected", add("L", steps.map((s) => s.net_loss.value))],
      ["Provision, all scenarios with their weights", { formula: `${provision.name}!E${total}`, value: result.provision.total }],
      [],
      ["Please read"],
      ...result.warnings.map((text): Cell[] => [text]),
      ["This is not investment, legal or accounting advice. You and your accountant own the final provision."],
      [`Made with Rollcast ${result.rollcast_version}`],
    ],
  };
}

export async function workbook(result: Result, checked: CheckedLoans, prepared: Prepared): Promise<Blob> {
  if (!checked.loans) throw new Error("there are no loans");
  const loans = await loanSheet(result, checked.loans, prepared);
  const provision = provisionSheet(result, loans);
  const wide = { width: 44 };
  const money = { width: 18, style: "money" as const };
  const count = { width: 12, style: "number" as const };
  return writeXlsx([
    summarySheet(result, provision),
    forecastSheet(result),
    provision,
    loans,
    movesSheet(result, prepared),
    testSheet(result),
    { name: "Late loans", columns: [count, { width: 24 }, count, money, { width: 28, style: "money" }, wide, wide, wide], rows: lateRows(result) },
    { name: "Checks", columns: [wide, wide, { width: 20 }, count, money, wide, wide], rows: problemRows(result) },
    { name: "Settings", columns: [{ width: 40 }, { width: 24, style: "number" }], rows: [["Setting", "Value"], ...settingRows(result.settings)] },
  ]);
}

/** A cell for a CSV file. A text that a spreadsheet would run as a formula gets a mark in front. */
export function csvCell(cell: Cell): string {
  if (cell === null) return "";
  if (typeof cell === "number") return Number.isFinite(cell) ? String(cell) : "";
  if (typeof cell === "object") return "day" in cell ? cell.day : String(cell.value);
  const text = /^[=+@\t\r\n]|^-(?!\d*\.?\d+$)/.test(cell) ? `'${cell}` : cell;
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

const toCsv = (rows: Cell[][]): Blob =>
  new Blob(["\ufeff", rows.map((row) => row.map(csvCell).join(",")).join("\r\n"), "\r\n"], { type: "text/csv" });

export const forecastCsv = (result: Result): Blob => toCsv(forecastSheet(result).rows);
export const lateLoansCsv = (result: Result): Blob => toCsv(lateRows(result));
/** The late loans in two random groups, in the order of the list. */
export function groupsCsv(result: Result, seed: number, oneIn: number): Blob {
  const groups = splitLate(result.late_loans, seed, oneIn);
  return toCsv([
    [...GROUP_COLUMNS],
    ...result.late_loans.map((loan, i) => [
      loan.loan_id,
      groups[i] ?? "contact",
      loan.days_late,
      loan.balance,
      loan.at_risk,
      // As text, so that a spreadsheet does not write the date in its own way.
      `split on ${result.book.report_date}`,
      seed,
    ]),
  ]);
}

export async function loansCsv(result: Result, checked: CheckedLoans, prepared: Prepared): Promise<Blob> {
  if (!checked.loans) throw new Error("there are no loans");
  return toCsv((await loanSheet(result, checked.loans, prepared)).rows.slice(1));
}
export const settingsFile = (result: Result): Blob =>
  new Blob([`${JSON.stringify(result.settings, null, 2)}\n`], { type: "application/json" });
