// @vitest-environment node
import { expect, test } from "vitest";
import { makePreview } from "../../tools/make-preview.ts";
import saved from "./preview.json";

// It makes a whole forecast, which is slow when other tests run at the same time.
test("the numbers on the first page are what the tool gives for the sample", { timeout: 60_000 }, async () => {
  // If this fails after a change of the model or the sample, run: node tools/make-preview.ts
  expect(saved).toEqual(await makePreview());
});
