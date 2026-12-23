// Split the late loans into two random groups, and measure later if contact helped.
//
// Nobody can tell from a loan file whether a call brings in money. A loan that pays after a call
// may have paid anyway. So a random part of the late loans waits, and the groups are compared later.

import type { LateLoan } from "./forecast.ts";
import type { Loans } from "./loans.ts";
import { DEFAULT, PAID_OFF, sum } from "./moves.ts";
import type { Table } from "./table.ts";
import { isoDate, readNumber } from "./values.ts";

/** Loans in each group. With fewer, luck decides. */
const FEWEST = 30;
const PRIME = 2 ** 31 - 1;
export const GROUP_COLUMNS = ["loan_id", "group", "days_late", "balance", "at_risk", "made", "seed"] as const;

export type Group = "contact" | "wait";

/** One loan of the test, as it was on the day of the split. */
export interface Member {
  loanId: string;
  group: Group;
  daysLate: number;
  balance: number;
}

interface Difference {
  contact: number;
  wait: number;
  difference: number;
  low: number;
  high: number;
}

export interface Comparison {
  made: string;
  until: string;
  verdict: "too_few" | "helps" | "hurts" | "not_clear";
  contact_loans: number;
  wait_loans: number;
  contact_balance: number;
  wait_balance: number;
  total_gain: number;
  /** Money paid by each loan since the split. */
  paid: Difference;
  /** The share of loans that went into default. */
  defaults: Difference;
}

/** The two groups cannot be compared, with the reason in plain words. */
export class ContactError extends Error {
  override name = "ContactError";
}

/**
 * Let one loan in each few wait, picked at random. The list is ranked by money at risk. It is cut
 * into blocks of neighbours, and one of each block waits. So both groups hold large and small
 * risks alike.
 */
export function splitLate(late: Pick<LateLoan, "loan_id">[], seed: number, oneIn: number): Group[] {
  if (!(oneIn >= 2 && oneIn <= 20)) throw new ContactError("Between 1 in 2 and 1 in 20 loans can wait.");
  if (!(seed >= 1 && seed < PRIME)) throw new ContactError(`The seed must lie between 1 and ${PRIME - 1}.`);
  let [state, waits] = [seed, 0];
  return late.map((_, place) => {
    if (place % oneIn === 0) {
      state = (state * 16807) % PRIME;
      waits = place + Math.floor((state / PRIME) * oneIn);
    }
    return place === waits ? "wait" : "contact";
  });
}

/** What each loan paid since the split, and whether it went into default. */
export function outcomes(members: Member[], made: string, loans: Loans, goneDays: number): [number, boolean][] {
  const wanted = new Map(members.map((member) => [member.loanId, [] as number[]]));
  let isLater = false;
  for (let i = 0; i < loans.count; i++) {
    if (isoDate(loans.date[i] ?? 0) <= made) continue;
    isLater = true;
    wanted.get(loans.ids[loans.loan[i] ?? -1] ?? "")?.push(i);
  }
  if (!isLater) throw new ContactError(`The loan file has no snapshot after ${made}, the day of the split.`);
  return members.map((member) => {
    const rows = wanted.get(member.loanId) ?? [];
    const last = rows.at(-1);
    if (last === undefined) {
      // The loan left the file before the next snapshot.
      const failed = member.daysLate >= goneDays;
      return [failed ? 0 : member.balance, failed];
    }
    const amounts = rows.map((i) => loans.numbers.amount_paid?.[i] ?? Number.NaN).filter((value) => !Number.isNaN(value));
    const ended = [loans.status[last], loans.next[last]];
    const failed = rows.some((i) => loans.status[i] === DEFAULT) || loans.next[last] === DEFAULT;
    const closed = ended.includes(PAID_OFF);
    const owed = loans.numbers.balance?.[last] ?? 0;
    const left = Number.isNaN(owed) ? 0 : owed;
    if (amounts.length) return [sum(amounts) + (closed && !failed ? left : 0), failed];
    return [failed ? 0 : Math.max(0, member.balance - (closed ? 0 : left)), failed];
  });
}

/** The mean, and how far it may be off by luck (one standard error). */
function meanAndError(values: number[]): [number, number] {
  if (!values.length) return [0, 0];
  const mean = sum(values) / values.length;
  if (values.length === 1) return [mean, 0];
  const spread = sum(values.map((value) => (value - mean) ** 2)) / (values.length - 1);
  return [mean, Math.sqrt(spread / values.length)];
}

/** The mean of each group and the difference, with a range that holds it 19 times out of 20. */
function differenceOf(values: Record<Group, number[]>): Difference {
  const [mean, error] = meanAndError(values.contact);
  const [other, otherError] = meanAndError(values.wait);
  const width = 1.96 * Math.sqrt(error ** 2 + otherError ** 2);
  const gain = mean - other;
  return { contact: mean, wait: other, difference: gain, low: gain - width, high: gain + width };
}

/** Compare the two groups with a loan file from a later month. */
export function measureGroups(members: Member[], made: string, loans: Loans, goneDays: number): Comparison {
  const results = outcomes(members, made, loans, goneDays);
  const paid: Record<Group, number[]> = { contact: [], wait: [] };
  const failed: Record<Group, number[]> = { contact: [], wait: [] };
  const owed = { contact: 0, wait: 0 };
  members.forEach(({ group, balance }, i) => {
    const [amount, hasFailed] = results[i] ?? [0, false];
    paid[group].push(amount);
    failed[group].push(hasFailed ? 1 : 0);
    owed[group] += balance;
  });
  const [money, defaults] = [differenceOf(paid), differenceOf(failed)];
  const [contact, wait] = [paid.contact.length, paid.wait.length];
  let verdict: Comparison["verdict"] = "not_clear";
  if (Math.min(contact, wait) < FEWEST) verdict = "too_few";
  else if (money.low > 0) verdict = "helps";
  else if (money.high < 0) verdict = "hurts";
  return {
    made,
    until: isoDate(loans.date.reduce((last, day) => Math.max(last, day), -Infinity)),
    verdict,
    contact_loans: contact,
    wait_loans: wait,
    contact_balance: owed.contact,
    wait_balance: owed.wait,
    total_gain: money.difference * contact,
    paid: money,
    defaults,
  };
}

/** The groups from the file that was saved on the day of the split. */
export function readGroups(table: Table): { members: Member[]; made: string } {
  const column = (name: string): ((row: number) => string) => {
    const found = table.columns[table.headers.indexOf(name)];
    return (row) => found?.words[found.codes[row] ?? -1]?.trim() ?? "";
  };
  const [id, group, days, balance, made] = [
    column("loan_id"),
    column("group"),
    column("days_late"),
    column("balance"),
    column("made"),
  ];
  const dates = new Set<string>();
  const members = Array.from({ length: table.count }, (_, row): Member => {
    const name = group(row).toLowerCase();
    const [late, owed] = [readNumber(days(row)), readNumber(balance(row))];
    const day = /\d{4}-\d\d-\d\d/.exec(made(row))?.[0];
    if ((name !== "contact" && name !== "wait") || !id(row) || late === null || owed === null || !day) {
      throw new ContactError(
        "This is not a groups file from Rollcast. It needs the columns loan_id, group, days_late, balance and made.",
      );
    }
    dates.add(day);
    // Our CSV puts a mark in front of a text that a spreadsheet would run.
    return { loanId: id(row).replace(/^'/, ""), group: name, daysLate: late, balance: owed };
  });
  const [day] = dates;
  if (!day || dates.size > 1) throw new ContactError("The groups file must hold the loans of one split.");
  if (new Set(members.map((member) => member.loanId)).size < members.length) {
    throw new ContactError("A loan is in the groups file twice.");
  }
  return { members, made: day };
}
