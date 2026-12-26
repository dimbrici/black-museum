// The harness spec's rules, checked in every order of steps the model of a package's life allows.
// package-life.ts says which part of that is bm's own code and which part is written by hand.

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { AS_BUILT, CAN_END, explore } from "./package-life.ts";

const told = (broken) => Object.entries(broken).map(([rule, way]) => `${rule}:\n${way.map((does, i) => `  ${i + 1}. ${does}`).join("\n")}`).join("\n");

test("no order of steps breaks a rule", () => {
  const { broken } = explore(AS_BUILT);
  assert.deepEqual(broken, {}, `broken rules, each with the shortest way there:\n${told(broken)}`);
});

// Each of these was a real mistake. Without them, a rule that can never fail would go unnoticed.
describe("a design with one decision missing breaks the rule it is there for", () => {
  const missing = {
    replacementKeepsRoute: "R8 the route never goes down",
    replacementKeepsFailedTests: "a test that failed a review passes before the merge",
    fixReportHasSection: CAN_END,
    conflictGetsExecutor: CAN_END,
    approvalIsForTheCode: "R1 merged code is approved",
    lateWordsDoNotCount: "R1 merged code is approved",
  };
  for (const [decision, rule] of Object.entries(missing)) {
    test(`${decision}: ${rule}`, () => {
      const { broken } = explore({ ...AS_BUILT, [decision]: false });
      assert.ok(broken[rule], `the search missed it; it found: ${told(broken) || "nothing"}`);
    });
  }
});
