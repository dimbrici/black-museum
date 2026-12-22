// Tests for the lane record: the names a worker gets, and what its last state means now.

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { assign, laneState } from "../lib/lanes.ts";
import { validateAgentName, validateTabLabel } from "../lib/orch-hygiene.mjs";
import { forAll, gen } from "./property.mjs";

describe("assign", () => {
  test("the executor writes the package report; reviewers write their own file", () => {
    assert.deepEqual(assign("T1", "r/T1.md", "implementation", 1), {
      work: "implementation", agent: "t1_executor", task: "T1-EXECUTOR1", tabLabel: "t1 - executor", report: "r/T1.md",
    });
    const second = assign("T1", "r/T1.md", "review", 2, { findings: "r/T1-review1.md" });
    assert.equal(second.agent, "t1_review2");
    assert.equal(second.report, "r/T1-review2.md");
    assert.equal(second.findings, "r/T1-review1.md");
  });

  test("any package id gives names herdr and the hygiene rules accept", () => {
    const id = gen.array(gen.pick([..."aZ9-_."]), 50);
    forAll(gen.record({ id, n: gen.int(1, 12), work: gen.pick(["readback", "implementation", "review"]) }), ({ id, n, work }) => {
      const a = assign(id.join(""), "r/x.md", work, n);
      assert.ok(validateAgentName(a.agent).ok, a.agent);
      assert.ok(validateTabLabel(a.tabLabel).ok, a.tabLabel);
    });
  });
});

describe("laneState", () => {
  const now = { head: "h1", cycle: 0 };
  const last = { n: 1, agent: "t1_x", task: "T1-X1", report: "r", cycle: 0, head: "h1", armedAt: 1, returned: 0 };
  const seen = (agent, outcome, reason) => ({ agent, result: outcome ? { outcome, reason: reason ?? null } : null });
  for (const [name, args, want] of [
    ["never started", ["review", undefined, undefined], "absent"],
    ["result thrown away", ["review", { ...last, void: true }, seen("idle", "pass")], "absent"],
    ["busy", ["review", last, seen("working")], "running"],
    ["idle, nothing reported yet", ["review", last, seen("idle")], "running"],
    ["gone without a result", ["implementation", last, seen("gone")], "lost"],
    ["reported, then left", ["implementation", last, seen("gone", "ready")], "reported"],
    ["reported, still ending its turn", ["implementation", last, seen("working", "ready")], "reported"],
    ["asked something", ["implementation", last, seen("idle", "question", "which?")], "reported"],
    ["asked something and got its answer", ["implementation", last, seen("working", "question", "which?")], "running"],
    ["blocked, and gone", ["implementation", last, seen("gone", "blocked", "x")], "lost"],
    ["reviewed another commit", ["review", { ...last, head: "h0" }, seen("idle", "pass")], "absent"],
    ["work of an earlier fix cycle", ["implementation", { ...last, cycle: 0 }, seen("idle", "ready"), { head: "h1", cycle: 1 }], "absent"],
  ]) {
    test(name, () => assert.equal(laneState(args[0], args[1], args[2], args[3] ?? now).state, want));
  }
});
