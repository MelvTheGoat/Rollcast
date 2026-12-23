// Adds the privacy rules and the offline worker to the built site.

import { createHash } from "node:crypto";
import { cpSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import type { Plugin } from "vite";

/** The browser blocks everything that is not on this list. The page can only talk to its own site. */
const RULES = [
  "default-src 'none'",
  // The Parquet reader unpacks some files with a small built-in program.
  "script-src 'self' 'wasm-unsafe-eval'",
  "style-src 'self'",
  "img-src 'self'",
  "connect-src 'self'",
  // The page starts its worker from a "blob:" address, so the worker gets these rules too.
  "worker-src 'self' blob:",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

const HEADERS: Record<string, string> = {
  "Content-Security-Policy": `${RULES}; frame-ancestors 'none'`,
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
};

/** The public forecasts and results. They are read from the site one by one, not saved for later. */
const RECORD = "track-record";

export function site(): Plugin {
  let folder = "dist";
  return {
    name: "rollcast-site",
    apply: "build",
    configResolved(config) {
      folder = join(config.root, config.build.outDir);
    },
    // The rules are also in the page itself, for hosts that cannot send headers.
    transformIndexHtml: () => [
      { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: RULES }, injectTo: "head-prepend" },
    ],
    closeBundle() {
      cpSync(new URL(`../../${RECORD}`, import.meta.url), join(folder, RECORD), { recursive: true });
      const files = readdirSync(folder, { recursive: true, withFileTypes: true })
        .filter((entry) => entry.isFile() && !["_headers", "offline.js"].includes(entry.name))
        .map((entry) => relative(folder, join(entry.parentPath, entry.name)).replaceAll("\\", "/"))
        .filter((file) => !file.startsWith(`${RECORD}/`))
        .sort();
      const hash = createHash("sha256");
      for (const file of files) hash.update(file).update(readFileSync(join(folder, file)));
      const worker = readFileSync(new URL("./offline.js", import.meta.url), "utf8")
        .replace("__VERSION__", JSON.stringify(hash.digest("hex").slice(0, 16)))
        .replace("__FILES__", JSON.stringify(files.map((file) => (file === "index.html" ? "./" : `./${file}`))));
      writeFileSync(join(folder, "offline.js"), worker);
      const headers = Object.entries(HEADERS).map(([name, value]) => `  ${name}: ${value}`);
      writeFileSync(join(folder, "_headers"), `/*\n${headers.join("\n")}\n`);
    },
  };
}
