import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { site } from "./tools/site.ts";

export default defineConfig({
  // Works at the top of a site and inside a folder.
  base: "./",
  plugins: [react(), site()],
  // The page also reads the shared rules, the models and the glossary.
  server: { fs: { allow: [".", "../docs", "../src/rollcast"] } },
  build: { rolldownOptions: { input: ["index.html", "track-record.html"] } },
  worker: { format: "es" },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
