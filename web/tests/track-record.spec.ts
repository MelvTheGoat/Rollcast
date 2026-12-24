import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

for (const [name, query] of [
  ["the list of pools", ""],
  ["the biggest misses", "?page=misses"],
  ["the status page", "?page=status"],
]) {
  test(`${name} has no known access problems and fits the screen`, async ({ page }) => {
    await page.goto(`/track-record.html${query}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("table").or(page.getByRole("list")).first()).toBeVisible();
    // The full list of pools is long. The checks look at the same parts on a short one.
    if (!query) await page.getByLabel("Lender").selectOption("Carvana");
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.emulateMedia({ colorScheme: "dark" });
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(extra).toBeLessThanOrEqual(0);
  });
}

test("the tool leads to the list, and the list to a pool with its saved forecasts", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Track record" }).click();
  await page.getByLabel("State").selectOption("All");
  await page.getByLabel("Lender").selectOption("Carvana");
  await page.getByRole("link", { name: "Carvana Auto Receivables Trust 2022 P3" }).click();
  await expect(page.getByRole("heading", { name: "Saved forecasts" })).toBeVisible();
  await expect(page.getByRole("row", { name: /^Cash, 12 months/ }).last()).toContainText("$31,804,116");
  await page.getByRole("button", { name: "Defaults" }).click();
  await expect(page.getByText("Defaults, by the first month of the forecast")).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("the public files can be read by other programs", async ({ request }) => {
  const index = (await (await request.get("/track-record/pools/index.json")).json()) as { pools: unknown[] };
  expect(index.pools.length).toBeGreaterThan(400);
  expect((await request.get("/track-record/forecasts/2026-12-23.json")).ok()).toBe(true);
});
