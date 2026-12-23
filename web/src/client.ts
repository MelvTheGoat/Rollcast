// The page's side of the web worker.

import workerFile from "./worker.ts?worker&url";
import type { Jobs, Reply, Setup } from "./worker.ts";

interface Waiting {
  resolve: (answer: unknown) => void;
  reject: (error: Error) => void;
  onProgress?: ((share: number) => void) | undefined;
}

/** Start the worker with the privacy rules of this page. A worker that is opened by its own
 * address would only get the rules that the host sends, and not every host can send them. */
function startWorker(): Worker {
  const start = `import ${JSON.stringify(new URL(workerFile, document.baseURI).href)};`;
  const address = URL.createObjectURL(new Blob([start], { type: "text/javascript" }));
  return new Worker(address, { type: "module" });
}

const MOST_HELPERS = 4;

/** Start workers that share the heavy work of the tool, one for each part of the processor. */
function startHelpers(tool: Worker): void {
  const count = Math.min(MOST_HELPERS, navigator.hardwareConcurrency || 1);
  if (count < 2) return;
  const ports = Array.from({ length: count }, () => {
    const { port1, port2 } = new MessageChannel();
    startWorker().postMessage({ job: "help", port: port2 } satisfies Setup, [port2]);
    return port1;
  });
  tool.postMessage({ job: "crew", ports } satisfies Setup, ports);
}

export class Client {
  private readonly worker = startWorker();
  private readonly waiting = new Map<number, Waiting>();
  private next = 1;

  constructor() {
    startHelpers(this.worker);
    this.worker.addEventListener("message", ({ data }: MessageEvent<Reply>) => {
      const job = this.waiting.get(data.id);
      if (!job) return;
      if ("share" in data) {
        job.onProgress?.(data.share);
        return;
      }
      this.waiting.delete(data.id);
      if ("error" in data) {
        const start = data.known ? "" : "Something went wrong in Rollcast itself. ";
        job.reject(new Error(start + data.error));
      } else job.resolve(data.answer);
    });
    this.worker.addEventListener("error", (event) => {
      const error = new Error(event.message || "The tool could not start. Reload the page and try again.");
      for (const job of this.waiting.values()) job.reject(error);
      this.waiting.clear();
    });
  }

  ask<Job extends keyof Jobs>(
    job: Job,
    ask: Jobs[Job]["ask"],
    onProgress?: (share: number) => void,
  ): Promise<Jobs[Job]["answer"]> {
    const id = this.next++;
    return new Promise((resolve, reject) => {
      this.waiting.set(id, { resolve: resolve as Waiting["resolve"], reject, onProgress });
      this.worker.postMessage({ id, job, ...ask });
    });
  }
}
