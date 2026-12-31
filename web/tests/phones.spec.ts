import { expect, test } from "@playwright/test";

// From the smallest phones in use to large ones, and some of them held sideways.
const SIZES = [
  [320, 568],
  [344, 882],
  [360, 640],
  [390, 664],
  [430, 932],
  [600, 960],
  [667, 375],
  [844, 390],
] as const;

test("nothing is cut off on phones of any size", async ({ page }) => {
  test.setTimeout(90_000);
  const cut = async (place: string) => {
    for (const [width, height] of SIZES) {
      await page.setViewportSize({ width, height });
      const parts = await page.evaluate(() => {
        const wide = [...document.querySelectorAll(".scroll")].filter((part) => part.scrollWidth > part.clientWidth + 1);
        const names = wide.map((part) => part.getAttribute("aria-label"));
        return document.documentElement.scrollWidth > document.documentElement.clientWidth ? [...names, "the page"] : names;
      });
      expect(parts, `${place}, ${width} wide`).toEqual([]);
    }
  };
  for (const address of ["/safety.html", "/track-record.html", "/track-record.html?page=misses", "/track-record.html?page=status"]) {
    await page.goto(address);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await cut(address);
  }
  await page.goto("/track-record.html");
  await page.getByRole("table", { name: "" }).getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Saved forecasts" })).toBeVisible();
  await cut("one pool");
  await page.goto("/");
  await cut("the first page");
  await page.getByRole("button", { name: /Sample: Small/ }).click();
  await page.getByRole("button", { name: "These are right, check my file" }).click();
  await expect(page.getByRole("heading", { name: "7. Take it with you" })).toBeVisible({ timeout: 30_000 });
  await cut("the result");
  // The bar at the top leads to the parts.
  await page.setViewportSize({ width: 390, height: 664 });
  await page.getByRole("link", { name: "Forecast", exact: true }).click();
  await expect(page.getByRole("heading", { name: "6. The forecast" })).toBeInViewport();
  // The long list of repairs starts closed, and one tap opens it.
  const closed = page.getByRole("button", { name: /^Show \d+ things? we changed or left out/ });
  await closed.click();
  await expect(closed).toBeHidden();
});
