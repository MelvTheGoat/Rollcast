import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { App } from "./App";

test("the page says what is not ready and what it costs", () => {
  render(<App />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("loan defaults");
  expect(screen.getByText(/not ready yet/)).toBeTruthy();
  expect(screen.getByText("Cost to run this site each month: 0.")).toBeTruthy();
});
