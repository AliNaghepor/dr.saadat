import assert from "node:assert/strict";
import test from "node:test";
import { faDigits, displayName } from "./format";

test("faDigits localizes time-like strings without changing separators", () => {
  assert.equal(faDigits("09:45:00"), "۰۹:۴۵:۰۰");
});

test("displayName omits empty name parts", () => {
  assert.equal(displayName("مریم", ""), "مریم");
  assert.equal(displayName("مریم", "کاظمی"), "مریم کاظمی");
});
