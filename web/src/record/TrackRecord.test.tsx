import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { TrackRecord } from "./TrackRecord.tsx";
import type { Pool, Saved } from "./data.ts";

const saved: Saved = {
  method: "model",
  forecast: [100, 300, 600, 1200],
  range: [[80, 120], [250, 350], null, [900, 1500]],
  simple_method: "last_three_months",
  simple_forecast: [150, 400, 700, 1400],
  actual: [110, null, null, null],
};
const past = { first_month: [], forecast: [], low: [], high: [], simple_method: [], actual: [] };
const pool: Pool = {
  cik: 7,
  name: "Test Trust 2025 1",
  lender: "Test",
  state: "live",
  loans_at_start: 1000,
  months: ["2025-01", "2025-02"],
  balance: [5000, 4000],
  late_60_percent: [0.5, null],
  saved_forecasts: [
    { made_on: "2025-04-20", first_month: "2025-04", data_to: "2025-03", cash: saved, defaults: saved, net_losses: saved },
  ],
  test: { horizon_in_months: 6, cash: past, defaults: past, net_losses: past },
};

/** Give each file name its content. */
function serve(files: Record<string, unknown>): void {
  vi.stubGlobal(
    "fetch",
    vi.fn((name: string) => {
      const content = files[name.replace("./track-record/", "")];
      return Promise.resolve({ ok: content !== undefined, json: () => Promise.resolve(content) });
    }),
  );
}

vi.stubGlobal("ResizeObserver", class {
  observe(): void {}
  disconnect(): void {}
});

afterEach(cleanup);

test("a pool page shows forecast, result and both errors, and says what is not known yet", async () => {
  serve({ "pools/7.json": pool });
  render(<TrackRecord query="?pool=7" />);
  expect(await screen.findByRole("heading", { level: 1, name: "Test Trust 2025 1" })).toBeTruthy();
  const cells = screen.getByRole("row", { name: /^Cash, 1 month/ }).querySelectorAll("td");
  expect([...cells].map((cell) => cell.textContent)).toEqual(["$100", "$80 to $120", "$110", "-$10", "$150", "$40"]);
  const later = screen.getByRole("row", { name: /^Defaults, 6 months/ }).querySelectorAll("td");
  expect([...later].map((cell) => cell.textContent)).toEqual(["600", "", "not known yet", "", "700", ""]);
});

test("a miss says how far off it was and what changed", async () => {
  const miss = { cik: 7, name: "Test Trust 2025 1", lender: "Test", target: "net_losses", first_month: "2025-04" };
  const numbers = { horizon_in_months: 6, forecast: 500, low: 400, high: 600, actual: 900 };
  serve({ "misses.json": { saved: [], test: [{ ...miss, ...numbers, what_changed: ["Loans that failed: 2%."] }] } });
  render(<TrackRecord query="?page=misses" />);
  expect(await screen.findByText(/That is \$400 more than forecast, outside the range/)).toBeTruthy();
  expect(screen.getByText("Loans that failed: 2%.")).toBeTruthy();
  expect(screen.getByText("No saved forecast has a result for six months yet.")).toBeTruthy();
});

test("an unknown pool leads back to the list", async () => {
  serve({});
  render(<TrackRecord query="?pool=99" />);
  expect((await screen.findByRole("alert")).textContent).toContain("could not be loaded");
  expect(screen.getByRole("link", { name: "See all pools" })).toBeTruthy();
});

test("the status page says how many problems there are", async () => {
  const checks = [
    { name: "Late files", ok: true, text: "None." },
    { name: "Accuracy", ok: null, text: "Too few results." },
    { name: "Links in the docs", ok: false, text: "Not found: one page." },
  ];
  serve({ "status.json": { checked_on: "2027-01-21", model_in_use: "model-2026-12-23", checks } });
  render(<TrackRecord query="?page=status" />);
  expect(await screen.findByText(/It found one problem/)).toBeTruthy();
  expect(screen.getAllByText(/All well|Not known yet|^Problem$/).map((found) => found.textContent)).toEqual([
    "All well",
    "Not known yet",
    "Problem",
  ]);
});
