import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const csv = (name: string, text: string) => ({ name, mimeType: "text/csv", buffer: Buffer.from(text) });

async function openSample(page: Page, name = "Car loans"): Promise<void> {
  await page.goto("/");
  await page.getByRole("button", { name: `Sample: ${name}` }).click();
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await expect(page.getByRole("heading", { name: "7. Take it with you" })).toBeVisible();
}

/** A small book with seven months. The names are easy to find if they leak. */
function smallBook(months = 7): string {
  const rows = ["Loan ID,Snapshot Date,Balance,Days Late,Interest Rate,Monthly Payment,Months Left"];
  for (let loan = 1; loan <= 40; loan++) {
    for (let month = 1; month <= months; month++) {
      const late = loan % 8 === 0 ? 30 * Math.max(0, month - 2) : 0;
      rows.push(`SECRETLOAN${loan},2026-0${month}-28,${77777 - month * 900},${late},9.5,1500,${60 - month}`);
    }
  }
  return rows.join("\n");
}

test("the empty page and the full result have no known access problems", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await openSample(page);
  await page.getByText("Settings: provision rules").click();
  await page.getByText("Show as a table").first().click();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.emulateMedia({ colorScheme: "dark" });
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("the printed report has the results, and no buttons", async ({ page }) => {
  await openSample(page);
  await page.emulateMedia({ media: "print", colorScheme: "dark" });
  await expect(page.getByRole("heading", { name: "6. The forecast" })).toBeVisible();
  // Words with a meaning are buttons too, but on paper they look like the text around them.
  await expect(page.locator("button:not(.term):visible")).toHaveCount(0);
  await expect(page.locator(".sheet")).toHaveCSS("background-color", "rgb(255, 255, 255)");
});

test("the full result fits the screen", async ({ page }) => {
  await openSample(page);
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(extra).toBeLessThanOrEqual(0);
  // On a phone of this size, no table has a part that is out of sight.
  const cut = await page.locator(".scroll").evaluateAll((parts) => parts.filter((part) => part.scrollWidth > part.clientWidth + 1).length);
  expect(cut).toBe(0);
  // The names of all steps start at the same place.
  const starts = await page.locator(".sheet section > h2").evaluateAll((names) => names.map((name) => name.getBoundingClientRect().left));
  expect(new Set(starts).size).toBe(1);
});

for (const name of ["Car loans", "Small business loans", "Short personal loans"]) {
  test(`the sample "${name}" goes from file to result and says it is made up`, async ({ page }) => {
    await openSample(page, name);
    await expect(page.getByText("Sample data. These loans are made up.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "5. The test on your past" })).toBeVisible();
    await expect(page.getByText(/The simple method was off by/).first()).toBeVisible();
  });
}

// The files are made by tools/make_messy_files.py, which says what is odd about each one.
// Loans that failed, or that owe nothing, are not open.
for (const [name, loans] of [
  ["messy-german.csv", 53],
  ["messy-bank-export.csv", 54],
  ["messy-workbook.xlsx", 55],
  ["messy-broken.csv", 55],
  ["messy-words-only.txt", 48],
] as const) {
  test(`the messy file ${name} gives a forecast without any help`, async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Loan file", { exact: true }).setInputFiles(`tests/files/${name}`);
    await page.getByRole("button", { name: "These are right, check my file" }).click();
    await expect(page.getByRole("heading", { name: "7. Take it with you" })).toBeVisible();
    await expect(page.getByText(new RegExp(`\\b${loans} open loans\\b`)).first()).toBeVisible();
    await expect(page.getByRole("heading", { name: "5. The test on your past" })).toBeVisible();
    await expect(page.getByText("NaN")).toHaveCount(0);
  });
}

test("no request carries user data", async ({ page, context, baseURL }) => {
  const seen: { url: string; method: string; body: string | null }[] = [];
  context.on("request", (request) => {
    seen.push({ url: request.url(), method: request.method(), body: request.postData() });
  });
  await page.goto("/");
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  const own = new Set((await page.evaluate(() => caches.keys())).length ? await page.evaluate(savedFiles) : []);
  expect(own.size).toBeGreaterThan(5);

  await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("SECRETNAME.csv", smallBook()));
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await expect(page.getByRole("heading", { name: "7. Take it with you" })).toBeVisible();
  await page.getByRole("button", { name: "Adverse" }).click();
  for (const label of ["Excel workbook with every step", "Loss for each loan, CSV", "Settings used"]) {
    const waiting = page.waitForEvent("download");
    await page.getByRole("button", { name: label }).click();
    await waiting;
  }

  // Every request asks for a file of the site itself, by its plain name, and sends nothing.
  for (const { url, method, body } of seen.filter(({ url }) => !url.startsWith("blob:"))) {
    expect(method, url).toBe("GET");
    expect(body, url).toBeNull();
    expect(url.startsWith(baseURL ?? "none"), url).toBe(true);
    expect(own.has(url) || url.endsWith("/offline.js"), url).toBe(true);
    expect(url).not.toContain("SECRET");
  }
  // Nothing is left behind in the browser either.
  const kept = await page.evaluate(async () => ({
    storage: localStorage.length + sessionStorage.length,
    databases: (await indexedDB.databases()).length,
    cookies: document.cookie,
  }));
  expect(kept).toEqual({ storage: 0, databases: 0, cookies: "" });
});

async function savedFiles(): Promise<string[]> {
  const cache = await caches.open((await caches.keys())[0] ?? "");
  return (await cache.keys()).map(({ url }) => url);
}

test("the browser stops the page and its worker from reaching another site", async ({ page }) => {
  await page.goto("/");
  const send = async (): Promise<string> => {
    try {
      await fetch("https://example.com/", { method: "POST", body: "loans", mode: "no-cors" });
      return "sent";
    } catch {
      return "stopped";
    }
  };
  expect(await page.evaluate(send)).toBe("stopped");
  const [worker] = await Promise.all([page.waitForEvent("worker"), page.getByRole("button", { name: /Sample: Car/ }).click()]);
  expect(await worker.evaluate(send)).toBe("stopped");
});

test("the tool works with the internet switched off", async ({ page, context }) => {
  await page.goto("/");
  await expect(page.getByText(/switch off your internet now/)).toBeVisible();
  await context.setOffline(true);
  await page.reload();
  await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("book.csv", smallBook()));
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await expect(page.getByRole("heading", { name: "7. Take it with you" })).toBeVisible();
  await expect(page.getByText("Sample data.")).toHaveCount(0);
});

test("without internet, the track record says so and does not show the tool", async ({ page, context }) => {
  await page.goto("/");
  await expect(page.getByText(/switch off your internet now/)).toBeVisible();
  await context.setOffline(true);
  // Some hosts drop the ".html".
  for (const address of ["/track-record.html", "/track-record", "/track-record?pool=1"]) {
    await page.goto(address);
    await expect(page.getByRole("alert")).toContainText("there is no internet");
    await expect(page.getByRole("heading", { name: "1. Choose your loan file" })).toHaveCount(0);
  }
});

test("the workbook that is saved is a real Excel file", async ({ page }) => {
  await openSample(page);
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "Excel workbook with every step" }).click();
  const file = await waiting;
  expect(file.suggestedFilename()).toBe("rollcast-forecast.xlsx");
  expect(readFileSync(await file.path()).subarray(0, 4)).toEqual(Buffer.from([0x50, 0x4b, 3, 4]));
});

test("a worse economy raises the provision", async ({ page }) => {
  await openSample(page);
  const heading = page.getByRole("heading", { name: /^Provision/ });
  const read = async (): Promise<number> => Number((await heading.innerText()).replace(/^.*: /, "").replace(/\D/g, ""));
  const before = await read();
  await page.getByRole("slider", { name: /Unemployment/ }).fill("8");
  await expect.poll(read).toBeGreaterThan(before);
});

test("a file without history uses the built-in model, and says so", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("one.csv", smallBook(1)));
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await expect(page.getByText(/uses only the built-in model, which learned from US car loans/)).toBeVisible();
  await expect(page.getByText("not tested on your loans", { exact: true })).toBeVisible();
  await expect(page.getByText(/There is no test, because/)).toBeVisible();
});

test("a weekly file without history asks for the user's own numbers", async ({ page }) => {
  const rows = ["Loan ID,Snapshot Date,Balance,Days Late,Interest Rate,Weekly Payment,Weeks Left"];
  for (let loan = 1; loan <= 20; loan++) {
    rows.push(`L${loan},2026-03-06,900,0,20,30,32`, `L${loan},2026-03-13,870,0,20,30,31`);
  }
  await page.goto("/");
  await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("weekly.csv", rows.join("\n")));
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await expect(page.getByText(/Three snapshots or more are needed/)).toBeVisible();
  const go = page.getByRole("button", { name: "Forecast with these numbers" });
  await expect(go).toBeDisabled();
  await page.getByRole("button", { name: "Fill in example numbers" }).click();
  await go.click();
  await expect(page.getByText(/The rest comes from the numbers you typed in/)).toBeVisible();
});

test("the page explains what changed since the last snapshot", async ({ page }) => {
  await openSample(page);
  await page.getByRole("button", { name: "Explain what changed since the last snapshot" }).click();
  await expect(page.getByRole("heading", { name: /^What changed since 2026-/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /^Provision: .*before/ })).toBeVisible();
});

test("late loans can be split into two random groups and compared later", async ({ page }) => {
  const open = async (months: number): Promise<void> => {
    await page.goto("/");
    await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("book.csv", smallBook(months)));
    await page.getByRole("button", { name: "These are right, check my file" }).click();
    await expect(page.getByRole("heading", { name: "8. Test if contact helps" })).toBeVisible();
  };
  await open(4);
  await page.getByLabel("Loans that wait").selectOption("2");
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save the two groups" }).click();
  const saved = readFileSync(await (await waiting).path());
  const rows = saved.toString("utf-8").trim().split("\r\n").slice(1);
  expect(rows).toHaveLength(5);
  expect(rows.filter((row) => row.includes(",wait,")).length).toBeGreaterThanOrEqual(2);

  await page.getByLabel("Groups file from an earlier month").setInputFiles({ name: "groups.csv", mimeType: "text/csv", buffer: saved });
  await expect(page.getByRole("alert")).toContainText("no snapshot after 2026-04-28");
  await open(7);
  await page.getByLabel("Groups file from an earlier month").setInputFiles({ name: "groups.csv", mimeType: "text/csv", buffer: saved });
  await expect(page.getByRole("heading", { name: "What happened from 2026-04-28 to 2026-07-28" })).toBeVisible();
  await expect(page.getByText(/That is too few to say anything/)).toBeVisible();
});

test("a file that cannot be read gives a clear message", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("bad.xlsx", "this is not a workbook"));
  await expect(page.getByRole("alert")).not.toBeEmpty();
  await expect(page.getByRole("alert")).not.toContainText("Rollcast itself");
});

// The files hold the first 30 loans of the car loan sample, written with Polars.
for (const kind of ["snappy", "zstd"]) {
  test(`a Parquet file packed with ${kind} can be read under the privacy rules`, async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Loan file", { exact: true }).setInputFiles(`tests/files/sample-${kind}.parquet`);
    await page.getByRole("button", { name: "These are right, check my file" }).click();
    await expect(page.getByRole("heading", { name: "7. Take it with you" })).toBeVisible();
  });
}

test("column matches can be saved and used again", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Loan file", { exact: true }).setInputFiles(csv("book.csv", smallBook()));
  await page.getByLabel("Days late", { exact: true }).selectOption("");
  await expect(page.getByText("Still needed: Days late.")).toBeVisible();
  await page.getByLabel("Days late", { exact: true }).selectOption("Days Late");
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save the matches for next month" }).click();
  const saved = await (await waiting).path();
  await page.getByLabel("Balance", { exact: true }).selectOption("");
  await page.getByLabel("Saved matches").setInputFiles({ name: "m.json", mimeType: "application/json", buffer: readFileSync(saved) });
  await expect(page.getByText("The saved matches are used.")).toBeVisible();
  await expect(page.getByLabel("Balance", { exact: true })).toHaveValue("Balance");
});

test("the keyboard is enough to get a forecast and read a chart", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Sample: Car/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#match-title")).toBeFocused();
  await page.getByRole("button", { name: "These are right, check my file" }).focus();
  await page.keyboard.press("Enter");
  const chart = page.getByRole("img", { name: /^Cash expected/ });
  await chart.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(page.locator(".tip")).toContainText("Jan 2027");
  await page.getByRole("button", { name: "backtest" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("A test on the past.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("A test on the past.")).toBeHidden();
});
