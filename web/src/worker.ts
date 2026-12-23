// Runs the tool away from the page, so the page never freezes.

import type { Result } from "./engine/forecast.ts";
import type { Mapping } from "./engine/mapping.ts";
import type { Settings } from "./engine/settings.ts";
import { Tool, type Checked, type Download, type Opened } from "./tool.ts";

/** What the page can ask for, and what it gets back. */
export interface Jobs {
  open: { ask: { file: File }; answer: Opened };
  check: { ask: { mapping: Mapping; reportDate: string | null; settings: Settings | null }; answer: Checked };
  forecast: { ask: { settings: Settings }; answer: Result };
  download: { ask: { kind: Download }; answer: Blob };
}
export type Ask = { [Job in keyof Jobs]: { id: number; job: Job } & Jobs[Job]["ask"] }[keyof Jobs];
export type Reply =
  | { id: number; answer: unknown }
  | { id: number; error: string; known: boolean }
  | { id: number; share: number };

const KNOWN = new Set(["ReadError", "ForecastError", "SettingsError", "MappingError"]);
const tool = new Tool();

function run(ask: Ask): unknown {
  switch (ask.job) {
    case "open":
      return tool.open(ask.file, (share) => {
        postMessage({ id: ask.id, share } satisfies Reply);
      });
    case "check":
      return tool.check(ask.mapping, ask.reportDate, ask.settings);
    case "forecast":
      return tool.forecast(ask.settings);
    case "download":
      return tool.download(ask.kind);
  }
}

// One job at a time, in the order they came in.
let last: Promise<void> = Promise.resolve();
addEventListener("message", ({ data }: MessageEvent<Ask>) => {
  last = last.then(async () => {
    try {
      postMessage({ id: data.id, answer: await run(data) } satisfies Reply);
    } catch (error) {
      const { name, message } = error as Error;
      postMessage({ id: data.id, error: message, known: KNOWN.has(name) } satisfies Reply);
    }
  });
});
