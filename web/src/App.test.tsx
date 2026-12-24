import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { App } from "./App.tsx";
import { axisTicks } from "./charts.tsx";
import { moneyFormat, plural } from "./format.ts";

test("the page starts with the file step, names its limits and what it costs", () => {
  render(<App />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Know what your loans will pay you");
  expect(screen.getByText(/It forecasts cash, defaults, losses and the provision/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "1. Choose your loan file" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: /^2/ })).toBeNull();
  expect(screen.getByText(/not investment, legal or accounting advice/)).toBeTruthy();
  expect(screen.getByText(/Cost to run this site each month: 0/)).toBeTruthy();
});

test("money is shown in the currency of the file, and without one if it is not known", () => {
  expect(moneyFormat("EUR")(1234.6)).toBe("€1,235");
  expect(moneyFormat("USD")(1_250_000, true)).toBe("$1.3M");
  expect(moneyFormat(null)(-0.2)).toBe("0");
  expect(moneyFormat("made up")(12)).toBe("12");
  expect([plural(1, "row"), plural(1200, "row")]).toEqual(["1 row", "1,200 rows"]);
});

test("the axis has clean steps that hold every value", () => {
  expect(axisTicks(0, 640_000)).toEqual([0, 200_000, 400_000, 600_000, 800_000]);
  expect(axisTicks(-5, 30)).toEqual([-10, 0, 10, 20, 30]);
  expect(axisTicks(0, 0).at(-1)).toBeGreaterThan(0);
});
