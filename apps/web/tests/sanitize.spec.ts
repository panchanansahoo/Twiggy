import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { sanitizeMessage } from "../src/lib/sanitize";

type Vector = { input: string; expected: string };

const vectors: Vector[] = JSON.parse(
  fs.readFileSync(
    path.resolve(__dirname, "../../../evals/sanitizer_vectors.json"),
    "utf8",
  ),
);

test("shared credential and control sanitization vectors match backend", () => {
  expect(vectors.length).toBeGreaterThanOrEqual(10);
  for (const vector of vectors) {
    expect(sanitizeMessage(vector.input), vector.input).toBe(vector.expected);
  }
});
