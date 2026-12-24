import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("the page about safety can be read without JavaScript, by everyone and on a phone", async ({ browser, baseURL }) => {
  const page = await (await browser.newContext({ javaScriptEnabled: false })).newPage();
  await page.goto(`${baseURL ?? ""}/safety.html`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Is my file safe?");
  await expect(page.getByText(/This (site|copy of the site) was made from/)).toBeVisible();
  await expect(page.locator("script")).toHaveCount(0);
});

for (const address of ["/safety.html", "/404.html"]) {
  test(`${address} has no known access problems and fits the screen`, async ({ page }) => {
    await page.goto(address);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.emulateMedia({ colorScheme: "dark" });
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(extra).toBeLessThanOrEqual(0);
  });
}

test("the tool leads to the page about safety, also without internet", async ({ page, context }) => {
  await page.goto("/");
  await expect(page.getByText(/switch off your internet now/)).toBeVisible();
  await context.setOffline(true);
  await page.getByRole("link", { name: "What happens to your file, and how to check it" }).click();
  await expect(page.getByRole("heading", { name: "Is my file safe?" })).toBeVisible();
});

test("without JavaScript, the tool says what it needs", async ({ browser, baseURL }) => {
  const page = await (await browser.newContext({ javaScriptEnabled: false })).newPage();
  await page.goto(baseURL ?? "");
  await expect(page.getByText(/JavaScript is switched off/)).toBeVisible();
});

test("an address that does not exist is an error, and not the tool", async ({ request }) => {
  for (const address of ["/.env", "/.git/config", "/admin", "/some/old/page"]) {
    expect((await request.get(address)).status(), address).toBe(404);
  }
  // Nothing about how the site is made is left in the folder by mistake.
  const saved = readFileSync("dist/offline.js", "utf8");
  expect(saved).not.toMatch(/\.map"|\.env|\.ts"/);
});

test("the site says how to report a problem, and which rules the browser must follow", async ({ request }) => {
  const contact = await (await request.get("/.well-known/security.txt")).text();
  expect(contact).toContain("Contact: https://github.com/MelvTheGoat/Rollcast/issues");
  const end = new Date(/Expires: (.*)/.exec(contact)?.[1] ?? "");
  expect(end.getTime()).toBeGreaterThan(Date.now());
  const headers = readFileSync("dist/_headers", "utf8");
  for (const name of ["Content-Security-Policy", "Strict-Transport-Security", "X-Content-Type-Options", "X-Frame-Options"]) {
    expect(headers).toContain(`  ${name}: `);
  }
});

test("one button takes the loans out of the page", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Sample: Car loans" }).click();
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await page.getByRole("button", { name: "Remove my file from this page" }).click();
  await expect(page.getByRole("heading", { name: "1. Choose your loan file" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "2. Match the columns" })).toHaveCount(0);
});
