// @vitest-environment node

// The random group test. The Python engine runs the same examples.

import { expect, test } from "vitest";
import cases from "../../../tests/cases/contact.json" with { type: "json" };
import { measureGroups, outcomes, readGroups, splitLate, type Group, type Member } from "./contact.ts";
import type { Loans } from "./loans.ts";
import { readTable } from "./reader.ts";
import { statuses } from "./spec.ts";
import { readDate } from "./values.ts";

test.each(cases.split)("$name", (item) => {
  expect(splitLate(item.late_loans, item.seed, item.one_in)).toEqual(item.groups);
});

test.each(cases.measure)("$name", (item) => {
  const place = (id: string | null): number => statuses.findIndex((status) => status.id === id);
  const ids = [...new Set(item.loans.map((loan) => loan.loan_id))];
  const loans = {
    count: item.loans.length,
    ids,
    loan: Int32Array.from(item.loans, (loan) => ids.indexOf(loan.loan_id)),
    date: Float64Array.from(item.loans, (loan) => readDate(loan.snapshot_date) ?? 0),
    status: Int8Array.from(item.loans, (loan) => place(loan.status)),
    next: Int8Array.from(item.loans, (loan) => place(loan.next_status)),
    numbers: {
      balance: Float64Array.from(item.loans, (loan) => loan.balance),
      amount_paid: Float64Array.from(item.loans, (loan) => loan.amount_paid ?? Number.NaN),
    },
  } as unknown as Loans;
  const members = (item.members as [string, Group, number, number][]).map(
    ([loanId, group, daysLate, balance]): Member => ({ loanId, group, daysLate, balance }),
  );
  expect(outcomes(members, item.made, loans, item.gone_days)).toEqual(item.results);
  const found = measureGroups(members, item.made, loans, item.gone_days);
  const { until, verdict, contact_loans, wait_loans } = item;
  expect(found).toMatchObject({ until, verdict, contact_loans, wait_loans });
  for (const measure of ["paid", "defaults"] as const) {
    expect(found[measure].contact).toBeCloseTo(item[measure].contact, 9);
    expect(found[measure].wait).toBeCloseTo(item[measure].wait, 9);
  }
});

const file = (text: string): Promise<ReturnType<typeof readGroups>> =>
  readTable(new Blob([text]), "groups.csv").then(readGroups);
const HEAD = "loan_id,group,days_late,balance,at_risk,made,seed\n";

test("a groups file can be read, and another file is refused", async () => {
  const { members, made } = await file(`${HEAD}'=A,wait,40,100.5,9,split on 2026-01-31,7\nB,contact,41,90,8,split on 2026-01-31,7\n`);
  expect(made).toBe("2026-01-31");
  expect(members[0]).toEqual({ loanId: "=A", group: "wait", daysLate: 40, balance: 100.5 });
  await expect(file("a,b\n1,2\n")).rejects.toThrow("not a groups file");
  await expect(file(`${HEAD}A,wait,40,1,1,2026-01-31,7\nB,wait,40,1,1,2026-02-28,7\n`)).rejects.toThrow("one split");
  await expect(file(`${HEAD}A,wait,40,1,1,2026-01-31,7\nA,wait,40,1,1,2026-01-31,7\n`)).rejects.toThrow("twice");
});
