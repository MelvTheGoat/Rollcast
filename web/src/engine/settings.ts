// The settings of a forecast: their starting values and the rules they must follow.

import { schemaProblems, settingsDefaults, statuses } from "./spec.ts";

export type TimeStep = "month" | "week";

/** How one path of the economy differs from today. */
export interface Change {
  unemployment_change: number;
  recovery_change: number;
  early_payoff_change: number;
}

export interface Scenario extends Change {
  id: string;
  label: string;
  weight: number;
}

export interface Settings {
  version: number;
  report_date: string | null;
  range: number;
  typed_moves: number[][] | null;
  built_in_model: "auto" | "car_loans" | "small_business" | "none";
  unemployment_effect: number;
  recovery: { share: number | null; steps: number | null };
  provision: {
    style: "ifrs9" | "cecl";
    stage_2_days: number;
    stage_3_days: number;
    discount: "loan_rate" | "none";
  };
  scenarios: Scenario[];
  time_step: TimeStep;
  steps: number;
  late_bands: number[];
  default_days: number;
  gone_default_days: number;
}

export interface Changes extends Partial<Omit<Settings, "recovery" | "provision">> {
  recovery?: Partial<Settings["recovery"]>;
  provision?: Partial<Settings["provision"]>;
}

const YEAR = 365.25;
export const STEPS_IN_YEAR: Record<TimeStep, number> = { month: 12, week: YEAR / 7 };

/** The settings break a rule. The message lists each problem. */
export class SettingsError extends Error {
  override name = "SettingsError";
}

export function defaultSettings(timeStep: TimeStep = "month"): Settings {
  return structuredClone(settingsDefaults[timeStep]) as Settings;
}

const isOne = (value: number): boolean => Math.abs(value - 1) <= 1e-6;
const sum = (values: number[]): number => values.reduce((a, b) => a + b, 0);

/** List everything that is wrong with the settings. */
export function settingsProblems(settings: Settings): string[] {
  const problems = schemaProblems("settings", settings);
  if (problems.length) return problems;
  const { late_bands: bands, provision, scenarios } = settings;
  if (bands.some((days, i) => i > 0 && days < (bands[i - 1] ?? 0))) {
    problems.push("late_bands: the days must rise");
  }
  if (settings.default_days <= Math.max(...bands)) {
    problems.push("default_days: must be above the last late band");
  }
  if (provision.stage_3_days <= provision.stage_2_days) {
    problems.push("provision.stage_3_days: must be above stage_2_days");
  }
  for (const row of settings.typed_moves ?? []) {
    if (!isOne(sum(row))) problems.push("typed_moves: each row must add up to 1");
  }
  if (new Set(scenarios.map((s) => s.id)).size !== scenarios.length) {
    problems.push("scenarios: each id must be used once");
  }
  if (!isOne(sum(scenarios.map((s) => s.weight)))) {
    problems.push("scenarios: the weights must add up to 1");
  }
  return problems;
}

/** Put changes on top of the starting settings and check the outcome. */
export function mergeSettings(changes: Changes, timeStep: TimeStep = "month"): Settings {
  const start = defaultSettings(changes.time_step ?? timeStep);
  const settings: Settings = {
    ...start,
    ...changes,
    recovery: { ...start.recovery, ...changes.recovery },
    provision: { ...start.provision, ...changes.provision },
  };
  const problems = settingsProblems(settings);
  if (problems.length) throw new SettingsError(problems.join("\n"));
  return settings;
}

/** The name to show for each status, with the days taken from the settings. */
export function statusLabels(settings: Settings): Record<string, string> {
  const bands = settings.late_bands;
  return Object.fromEntries(
    statuses.map(({ id, label }) => {
      const band = /^late_(\d)$/.exec(id);
      if (!band) return [id, label];
      const place = Number(band[1]);
      const next = bands[place];
      const from = String(bands[place - 1] ?? "");
      const to = next === undefined ? "" : String(next - 1);
      return [id, label.replaceAll("{from}", from).replaceAll("{to}", to)];
    }),
  );
}
