import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { site } from "./tools/site.ts";

export default defineConfig({
  // Works at the top of a site and inside a folder.
  base: "./",
  // Each page is a file of its own. An address that does not exist is an error, not the first page.
  appType: "mpa",
  plugins: [react(), site()],
  // The page also reads the shared rules, the models and the glossary.
  server: { fs: { allow: [".", "../docs", "../src/rollcast"] } },
  build: { rolldownOptions: { input: ["index.html", "track-record.html", "safety.html", "404.html"] } },
  worker: { format: "es" },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
