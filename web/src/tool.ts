// The work behind the page: open a file, check it, forecast, and make the files to take away.
// It runs in a web worker, so the page stays smooth. Nothing here uses the network.

import { forecastCsv, lateLoansCsv, loansCsv, settingsFile, workbook } from "./export/files.ts";
import { hasModel } from "./engine/builtIn.ts";
import { makeForecast, prepare, type Prepared, type Result } from "./engine/forecast.ts";
import { checkLoans, type CheckedLoans, type Problem } from "./engine/loans.ts";
import { guessMapping, type Mapping } from "./engine/mapping.ts";
import { readTable } from "./engine/reader.ts";
import type { Settings } from "./engine/settings.ts";
import type { Table } from "./engine/table.ts";

export interface Opened {
  name: string;
  count: number;
  headers: string[];
  /** A few different values from each column. */
  examples: string[][];
  mapping: Mapping;
  sure: string[];
  dateOrderUnclear: boolean;
}

export interface Checked {
  problems: Problem[];
  settings: Settings;
  reportDate: string | null;
  snapshots: number;
  case: string;
  /** False if a problem must be fixed first. */
  canGoOn: boolean;
  /** True if there is no history and no built-in model, so the user must type the moves. */
  needsMoves: boolean;
}

export type Download = "workbook" | "forecast" | "loans" | "late" | "settings";

/** Settings that change how the file is read. A change of these needs a new check. */
const readingPart = (s: Settings): string =>
  JSON.stringify([s.time_step, s.late_bands, s.default_days, s.gone_default_days, s.report_date]);
/** Settings that change what is learned. The others only change the last part of the work. */
const learningPart = (s: Settings): string =>
  JSON.stringify([s.typed_moves, s.built_in_model, s.recovery, s.steps, s.range, s.unemployment_effect]);

export class Tool {
  private table: Table | null = null;
  private mapping: Mapping | null = null;
  private reportDate: string | null = null;
  private dateOrderUnclear = false;
  private checked: CheckedLoans | null = null;
  private prepared: Prepared | null = null;
  private result: Result | null = null;

  async open(file: File, onProgress?: (share: number) => void): Promise<Opened> {
    this.checked = this.prepared = this.result = null;
    this.table = await readTable(file, file.name, onProgress);
    const { headers, columns, count } = this.table;
    const { mapping, sure, dateOrderUnclear } = guessMapping(this.table);
    this.dateOrderUnclear = dateOrderUnclear;
    const examples = columns.map(({ words }) => words.filter((word) => word.trim()).slice(0, 3));
    return { name: file.name, count, headers, examples, mapping, sure: [...sure], dateOrderUnclear };
  }

  check(mapping: Mapping, reportDate: string | null, settings: Settings | null): Checked {
    if (!this.table) throw new Error("Open a file first.");
    this.mapping = mapping;
    this.reportDate = reportDate;
    const checked = checkLoans(this.table, mapping, {
      settings,
      reportDate,
      dateOrderUnclear: this.dateOrderUnclear,
    });
    this.checked = checked;
    this.prepared = this.result = null;
    return {
      problems: checked.problems,
      settings: checked.settings,
      reportDate: checked.reportDate,
      snapshots: checked.snapshots,
      case: checked.case,
      canGoOn: checked.loans !== null,
      needsMoves: checked.case === "no_history" && !hasModel(checked.settings),
    };
  }

  async forecast(settings: Settings): Promise<Result> {
    if (!this.checked || !this.mapping) throw new Error("Check the file first.");
    const before = this.checked.settings;
    if (readingPart(settings) !== readingPart(before)) this.check(this.mapping, this.reportDate, settings);
    else if (learningPart(settings) !== learningPart(before)) this.prepared = null;
    this.checked = { ...this.checked, settings };
    this.prepared ??= await prepare(this.checked);
    this.result = await makeForecast(this.checked, this.prepared);
    return this.result;
  }

  async download(kind: Download): Promise<Blob> {
    const { result, checked, prepared } = this;
    if (!result || !checked || !prepared) throw new Error("Make a forecast first.");
    switch (kind) {
      case "workbook":
        return workbook(result, checked, prepared);
      case "forecast":
        return forecastCsv(result);
      case "loans":
        return loansCsv(result, checked, prepared);
      case "late":
        return lateLoansCsv(result);
      case "settings":
        return settingsFile(result);
    }
  }
}
