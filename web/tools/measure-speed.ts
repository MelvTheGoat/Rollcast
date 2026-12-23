// Measure how long the page needs for a large book, in a real browser.
// Use: npm run build, then: node tools/measure-speed.ts [loans] [months] [file to write]
//
// The loans are made up. The time runs from the click that starts the check to the full result.

import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync, createWriteStream } from "node:fs";
import { cpus, tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const [loans = 100_000, months = 6] = process.argv.slice(2, 4).map(Number);
const ADDRESS = "http://localhost:4179/";

/** The same numbers in every run. */
let seed = 1;
const random = (): number => (seed = (seed * 16807) % 2147483647) / 2147483647;

async function makeFile(path: string): Promise<void> {
  const file = createWriteStream(path);
  const names = "Loan ID,Snapshot Date,Balance,Days Late,Interest Rate,Scheduled Payment,Months Left,Start Date";
  file.write(`${names},Original Amount,Credit Score,Collateral Value,Amount Paid,Product\n`);
  for (let loan = 0; loan < loans; loan++) {
    const [left, owed] = [20 + Math.floor(random() * 40), 5000 + random() * 20000];
    const [score, rate] = [500 + Math.floor(random() * 300), (5 + random() * 20).toFixed(2)];
    const pay = ((owed / left) * 1.1).toFixed(2);
    let late = 0;
    let rows = "";
    for (let month = 0; month < months; month++) {
      if (random() < 0.05) late = random() < 0.5 ? late + 30 : 0;
      const balance = (owed * (1 - month * 0.02)).toFixed(2);
      const start = `2022-0${1 + (loan % 9)}-10`;
      rows += `L${loan},2024-${String(month + 1).padStart(2, "0")}-28,${balance},${late},${rate},${pay},${left - month},`;
      rows += `${start},${(owed * 1.3).toFixed(0)},${score},${(owed * 1.2).toFixed(0)},${late ? 0 : pay},car\n`;
    }
    if (!file.write(rows)) await new Promise((resolve) => file.once("drain", resolve));
  }
  await new Promise((resolve) => file.end(resolve));
}

const path = join(mkdtempSync(join(tmpdir(), "rollcast-")), "book.csv");
await makeFile(path);
const server = spawn("npx", ["vite", "preview", "--port", "4179", "--strictPort"], { stdio: "ignore", detached: true });
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  for (let tries = 0; ; tries++) {
    try {
      await page.goto(ADDRESS);
      break;
    } catch (error) {
      if (tries > 20) throw error;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
  }
  const begin = performance.now();
  await page.getByLabel("Loan file", { exact: true }).setInputFiles(path);
  const go = page.getByRole("button", { name: "These are right, check my file" });
  await go.waitFor({ timeout: 100_000 });
  const read = performance.now();
  await go.click();
  await page.getByRole("heading", { name: "7. Take it with you" }).waitFor({ timeout: 100_000 });
  const done = performance.now();
  const seconds = (from: number, to: number): number => Math.round((to - from) / 100) / 10;
  const found = {
    loans,
    months,
    rows: loans * months,
    seconds_to_read: seconds(begin, read),
    seconds_to_result: seconds(read, done),
    processor: cpus()[0]?.model ?? "not known",
    processor_threads: cpus().length,
    browser: browser.version(),
  };
  console.log(JSON.stringify(found, null, 1));
  if (process.argv[4]) writeFileSync(process.argv[4], `${JSON.stringify(found, null, 1)}\n`);
} finally {
  await browser.close();
  if (server.pid) process.kill(-server.pid);
}
