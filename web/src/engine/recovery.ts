// Learn how much money comes back after a default, and when.

import type { Loans } from "./loans.ts";
import { DEFAULT, sum } from "./moves.ts";
import { STEPS_IN_YEAR, type Settings } from "./settings.ts";
import { engine } from "./spec.ts";

export interface OldDefault {
  /** Place in the list of checked loans. */
  place?: number;
  lost: number;
  age: number;
  balance: number;
  rate: number;
}

export interface Recovery {
  /** Share of the defaulted balance that comes back at each age. Age 0 is the default step. */
  curve: number[];
  defaultsSeen: number;
  learned: boolean;
}

interface DefaultEvent {
  period: number;
  lost: number;
  seenToFail: boolean;
}

const at = (list: ArrayLike<number> | undefined, i: number): number => list?.[i] ?? Number.NaN;
const orZero = (value: number): number => (Number.isNaN(value) ? 0 : value);

/** The default of each loan that failed in the file, by loan number. */
export function defaultEvents(loans: Loans): Map<number, DefaultEvent> {
  const { balance, charged_off_amount: chargedOff } = loans.numbers;
  const events = new Map<number, DefaultEvent>();
  for (let i = 0; i < loans.count; i++) {
    const loan = at(loans.loan, i);
    const hasBefore = at(loans.loan, i - 1) === loan;
    const isLast = at(loans.loan, i + 1) !== loan;
    if (at(loans.status, i) === DEFAULT) {
      if (hasBefore && at(loans.status, i - 1) === DEFAULT) continue;
      const lost = at(chargedOff, i) > 0 ? at(chargedOff, i) : at(balance, hasBefore ? i - 1 : i);
      events.set(loan, { period: at(loans.period, i), lost, seenToFail: hasBefore });
    } else if (isLast && at(loans.next, i) === DEFAULT) {
      events.set(loan, { period: at(loans.period, i) + 1, lost: at(balance, i), seenToFail: true });
    }
  }
  return events;
}

/**
 * Use the typed share if there is one. If not, learn the curve from the file. With a usual curve,
 * the two are mixed: 30 defaults in the file weigh as much as the curve.
 */
export function learnRecovery(loans: Loans, settings: Settings, usual: number[] = []): Recovery {
  const inMonth = STEPS_IN_YEAR[settings.time_step] / 12;
  const { share: typedShare, steps: typedSteps } = settings.recovery;
  const { amount_paid: amount, recovered_amount: recovered } = loans.numbers;
  const events = new Map([...defaultEvents(loans)].filter(([, event]) => event.seenToFail));
  let known = false;
  let last = -Infinity;
  const byAge = new Map<number, number>();
  for (let i = 0; i < loans.count; i++) {
    last = Math.max(last, at(loans.period, i));
    const isDefault = at(loans.status, i) === DEFAULT;
    if (!Number.isNaN(at(recovered, i)) || (isDefault && !Number.isNaN(at(amount, i)))) known = true;
    const event = isDefault ? events.get(at(loans.loan, i)) : undefined;
    if (!event) continue;
    const age = at(loans.period, i) - event.period;
    const later = age > 0 ? orZero(at(amount, i)) : 0;
    byAge.set(age, (byAge.get(age) ?? 0) + Math.max(0, orZero(at(recovered, i))) + later);
  }
  const weight = usual.length ? engine.few_defaults : 0;
  let curve = usual.length ? usual : [0];
  if (events.size && known) {
    const shares: number[] = [];
    for (let age = 0; age <= Math.round(engine.recovery_months * inMonth); age++) {
      const watched = [...events.values()].filter((event) => event.period <= last - age);
      const lost = sum(watched.map((event) => event.lost));
      if (watched.length < Math.min(5, events.size) || lost <= 0) break;
      const found = (byAge.get(age) ?? 0) / lost;
      shares.push((found * watched.length + (usual[age] ?? 0) * weight) / (watched.length + weight));
    }
    curve = [...shares, ...usual.slice(shares.length)];
    if (!curve.length) curve = [0];
    const total = Math.max(1, sum(curve));
    curve = curve.map((share) => share / total);
  }
  const learned = typedShare === null && known && events.size > 0;
  if (typedShare !== null || typedSteps !== null) {
    const share = typedShare ?? sum(curve);
    const steps = typedSteps ?? Math.round(engine.typed_recovery_months * inMonth);
    curve = [0, ...new Array<number>(steps).fill(share / steps)];
  }
  return { curve, defaultsSeen: events.size, learned };
}

/** The loans that already failed, with what they owed then and what they owe now. */
export function oldDefaults(loans: Loans, aYear: number): OldDefault[] {
  const events = defaultEvents(loans);
  const { balance, interest_rate: rate } = loans.numbers;
  const old: OldDefault[] = [];
  for (let i = 0; i < loans.count; i++) {
    if (at(loans.period, i) !== 0 || at(loans.status, i) !== DEFAULT) continue;
    const event = events.get(at(loans.loan, i));
    old.push({
      place: i,
      lost: event?.lost ?? 0,
      age: -(event?.period ?? 0),
      balance: at(balance, i),
      rate: at(rate, i) / aYear,
    });
  }
  return old;
}

/** Money that comes back at each step, from new defaults and from old ones. */
export function recoveries(curve: number[], failed: number[], old: OldDefault[]): number[] {
  return failed.map((_, step) => {
    let money = 0;
    for (let age = 0; age <= step && age < curve.length; age++) {
      money += (failed[step - age] ?? 0) * (curve[age] ?? 0);
    }
    for (const { lost, age } of old) money += lost * (curve[age + step + 1] ?? 0);
    return money;
  });
}
