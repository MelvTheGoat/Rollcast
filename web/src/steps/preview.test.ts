// @vitest-environment node
import { expect, test } from "vitest";
import { makePreview } from "../../tools/make-preview.ts";
import saved from "./preview.json";

test("the numbers on the first page are what the tool gives for the sample", async () => {
  // If this fails after a change of the model or the sample, run: node tools/make-preview.ts
  expect(saved).toEqual(await makePreview());
});
