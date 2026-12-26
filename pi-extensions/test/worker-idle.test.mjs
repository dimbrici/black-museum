// Two rules about a worker that stands still, checked in every order of steps the model allows.
// worker-idle.ts says which part of that is bm's own code and which part is written by hand.

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { explore, told } from "./search.ts";
import { AS_BUILT, NO_HAND_IN_WHILE_RUNNING, SOMEONE_ACTS, workerIdle } from "./worker-idle.ts";

test("no order of steps breaks a rule", () => {
  const found = explore(workerIdle(AS_BUILT));
  assert.deepEqual(found.broken, {}, `broken rules, each with the shortest way there:\n${told(found)}`);
});

describe("a design with one decision missing breaks the rule it is there for", () => {
  const missing = {
    waitsForCommand: NO_HAND_IN_WHILE_RUNNING,
    verdictWaitsForCommand: NO_HAND_IN_WHILE_RUNNING,
    waitingNeedsWatcher: SOMEONE_ACTS,
    everyOtherStopIsReported: SOMEONE_ACTS,
  };
  for (const [decision, rule] of Object.entries(missing)) {
    test(`${decision}: ${rule}`, () => {
      const found = explore(workerIdle({ ...AS_BUILT, [decision]: false }));
      assert.ok(found.broken[rule], `the search missed it; it found: ${told(found)}`);
    });
  }
});
