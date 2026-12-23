// The public files of the track record. They are made by pipeline/publish.py.

export type Target = "cash" | "defaults" | "net_losses";
export const TARGETS: Target[] = ["cash", "defaults", "net_losses"];
export const NAMES: Record<Target, string> = { cash: "Cash", defaults: "Defaults", net_losses: "Net losses" };
/** The words of docs/results.md for the methods. */
export const METHODS: Record<string, string> = {
  model: "monthly move model",
  last_three_months: "last three months",
  average_moves: "average moves",
  loss_curve: "loss curve",
};

type Range = [number, number] | null;

export interface Quality {
  target: Target;
  horizon_in_months: number;
  forecasts: number;
  error_percent: number;
  simple_error_percent: number;
  inside_range_percent: number | null;
}

export interface Summary {
  days: string[];
  live_pools: number;
  simple_method: string;
  saved: Quality[];
  test: Quality[];
}

export type PoolState = "live" | "ended" | "left out";

export type PoolEntry = {
  cik: number;
  name: string;
  lender: string;
  state: PoolState;
  first_month: string;
  last_month: string;
  balance?: number;
  reasons?: string[];
} & Partial<Record<Target, { forecast: number; range: Range }>>;

export interface Index {
  forecasts_made_on: string;
  forecast_first_month: string;
  pools: PoolEntry[];
}

export interface Saved {
  method: string;
  forecast: number[];
  range: Range[];
  simple_method: string;
  simple_forecast: number[];
  actual: (number | null)[];
}

export type SavedForecast = { made_on: string; first_month: string; data_to: string } & Record<Target, Saved>;

export interface Past {
  first_month: string[];
  forecast: number[];
  low: (number | null)[];
  high: (number | null)[];
  simple_method: (number | null)[];
  actual: number[];
}

export type Pool = {
  cik: number;
  name: string;
  lender: string;
  state: PoolState;
  loans_at_start: number;
  months: string[];
  balance: (number | null)[];
  late_60_percent: (number | null)[];
  saved_forecasts: SavedForecast[];
  test: { horizon_in_months: number } & Record<Target, Past>;
};

export interface Miss {
  cik: number;
  name: string;
  lender: string;
  target: Target;
  first_month: string;
  horizon_in_months: number;
  forecast: number;
  low: number | null;
  high: number | null;
  actual: number;
  what_changed: string[];
}

export interface Misses {
  saved: Miss[];
  test: Miss[];
}

export interface Status {
  checked_on: string;
  model_in_use: string | null;
  checks: { name: string; ok: boolean | null; text: string }[];
}

export async function load<T>(name: string): Promise<T> {
  const answer = await fetch(`./track-record/${name}`);
  if (!answer.ok) throw new Error(`The file ${name} could not be loaded.`);
  return (await answer.json()) as T;
}
