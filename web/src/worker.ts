// Runs the tool away from the page, so the page never freezes.

import type { Explained } from "./engine/change.ts";
import type { Comparison } from "./engine/contact.ts";
import { doTask, setHelpers, type Helper, type Task } from "./engine/crew.ts";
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
  explain: { ask: object; answer: Explained };
  split: { ask: { oneIn: number }; answer: Blob };
  measure: { ask: { file: File }; answer: Comparison };
}
export type Ask = { [Job in keyof Jobs]: { id: number; job: Job } & Jobs[Job]["ask"] }[keyof Jobs];
export type Reply =
  | { id: number; answer: unknown }
  | { id: number; error: string; known: boolean }
  | { id: number; share: number };

/** The page starts some more workers that only help with the heavy work. */
export type Setup = { job: "help"; port: MessagePort } | { job: "crew"; ports: MessagePort[] };
type HelperReply = { ready: true } | { id: number; answer: ReturnType<typeof doTask> } | { id: number; failed: true };

/** Work for the tool that is at the other end. */
function help(port: MessagePort): void {
  port.onmessage = ({ data: { id, task } }: MessageEvent<{ id: number; task: Task }>) => {
    try {
      port.postMessage({ id, answer: doTask(task) } satisfies HelperReply);
    } catch {
      port.postMessage({ id, failed: true } satisfies HelperReply);
    }
  };
  port.postMessage({ ready: true } satisfies HelperReply);
}

/** Use each helper from the moment it says that it is ready. */
function useHelpers(ports: MessagePort[]): void {
  const ready: Helper[] = [];
  for (const port of ports) {
    const waiting = new Map<number, (reply: HelperReply) => void>();
    let next = 0;
    port.onmessage = ({ data }: MessageEvent<HelperReply>) => {
      if ("ready" in data) {
        ready.push((task) => {
          const id = next++;
          return new Promise((resolve) => {
            // If a helper fails, the tool does the task itself. Then a real mistake shows up here.
            waiting.set(id, (reply) => {
              waiting.delete(id);
              resolve("answer" in reply ? reply.answer : Promise.resolve().then(() => doTask(task)));
            });
            port.postMessage({ id, task });
          });
        });
        setHelpers(ready);
      } else waiting.get(data.id)?.(data);
    };
  }
}

const KNOWN = new Set(["ReadError", "ForecastError", "SettingsError", "MappingError", "ContactError"]);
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
    case "explain":
      return tool.explain();
    case "split":
      return tool.split(ask.oneIn);
    case "measure":
      return tool.measure(ask.file);
    case "download":
      return tool.download(ask.kind);
  }
}

// One job at a time, in the order they came in.
let last: Promise<void> = Promise.resolve();
addEventListener("message", ({ data }: MessageEvent<Ask | Setup>) => {
  if (data.job === "help") {
    help(data.port);
    return;
  }
  if (data.job === "crew") {
    useHelpers(data.ports);
    return;
  }
  last = last.then(async () => {
    try {
      postMessage({ id: data.id, answer: await run(data) } satisfies Reply);
    } catch (error) {
      const { name, message } = error as Error;
      postMessage({ id: data.id, error: message, known: KNOWN.has(name) } satisfies Reply);
    }
  });
});
