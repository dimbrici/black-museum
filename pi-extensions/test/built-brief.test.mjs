// Tests for lib/built-brief.mjs: which dispatches get a brief built from the
// package file, and the build_brief arguments and output path for them.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, test } from "node:test";

import { briefPlan } from "../lib/built-brief.mjs";

const base = { reportPath: ".planning/reports/P1.md" };
const handWritten = { ...base, briefPath: "b.md" };

describe("briefPlan", () => {
  test("implementation builds beside the report", () => {
    const plan = briefPlan({ ...base, role: "implementation", package: "P1" });
    assert.deepEqual(plan, {
      build: true,
      kind: "implementation",
      out: ".planning/reports/P1.brief.md",
      args: ["P1", "implementation", "--report", ".planning/reports/P1.md", "--out", ".planning/reports/P1.brief.md"],
    });
  });

  test("work on a branch the base was merged into gets its own brief file and says so", () => {
    const plan = briefPlan({ ...base, role: "implementation", package: "P1", takesBase: true });
    assert.equal(plan.out, ".planning/reports/P1.merge.brief.md");
    assert.equal(plan.args.at(-1), "--takes-base");
  });

  test("a fix cycle gets its own brief file and passes cycle and findings", () => {
    const plan = briefPlan({ ...base, role: "implementation", package: "P1", fixCycle: 2, findings: "f.md" });
    assert.equal(plan.out, ".planning/reports/P1.fix2.brief.md");
    assert.deepEqual(plan.args.slice(-4), ["--fix", "2", "--findings", "f.md"]);
  });

  test("a re-review passes findings only", () => {
    const plan = briefPlan({ role: "reviewer", package: "P1", reportPath: "r/P1-review2.md", findings: "f.md" });
    assert.equal(plan.out, "r/P1-review2.brief.md");
    assert.deepEqual(plan.args.slice(-2), ["--findings", "f.md"]);
  });

  test("a read-back passes --readback", () => {
    const plan = briefPlan({ role: "reviewer", package: "P1", reportPath: "r/P1-readback.md", readback: true });
    assert.equal(plan.out, "r/P1-readback.brief.md");
    assert.deepEqual(plan.args.slice(-1), ["--readback"]);
  });

  test("readback is only for the reviewer", () => {
    assert.match(briefPlan({ ...base, role: "implementation", package: "P1", readback: true }).error, /readback/);
    assert.match(briefPlan({ ...base, role: "planning", briefPath: "b.md", readback: true }).error, /readback/);
  });

  test("a report path without .md still gets a .brief.md sibling", () => {
    assert.equal(briefPlan({ role: "reviewer", package: "P1", reportPath: "r/review" }).out, "r/review.brief.md");
  });

  test("implementation and reviewer refuse a hand-written brief", () => {
    for (const role of ["implementation", "reviewer"]) {
      const plan = briefPlan({ ...base, role, package: "P1", briefPath: "x.md" });
      assert.match(plan.error, /built from the package/);
    }
  });

  test("implementation and reviewer need a package", () => {
    for (const role of ["implementation", "reviewer"]) {
      assert.match(briefPlan({ ...base, role }).error, /needs package/);
      assert.match(briefPlan({ ...base, role, package: "  " }).error, /needs package/);
    }
  });

  test("other roles keep a hand-written brief and take no build options", () => {
    assert.deepEqual(briefPlan({ ...handWritten, role: "planning" }), { build: false, kind: "other" });
    assert.match(briefPlan({ ...base, role: "planning" }).error, /needs briefPath/);
    assert.match(briefPlan({ ...base, role: "planning", briefPath: "b.md", fixCycle: 1 }).error, /fixCycle, findings and readback/);
  });

  test("the kind decides which outcomes the worker may report", () => {
    const kind = (p) => briefPlan({ ...base, package: "P1", ...p }).kind;
    assert.equal(kind({ role: "implementation" }), "implementation");
    assert.equal(kind({ role: "reviewer" }), "review");
    assert.equal(kind({ role: "reviewer", readback: true }), "readback");
    assert.equal(briefPlan({ ...handWritten, role: "research" }).kind, "other");
  });

  test("every worker fragment names orch_report and carries no old text marker", () => {
    const dir = join(import.meta.dirname, "..", "..", "framework", "skills", "deliver-task", "fragments");
    const oldMarker = /\b(IMPLEMENTATION_READY_FOR_REVIEW|IMPLEMENTATION_BLOCKED|BRIEF_REJECTED|REVIEW_COMPLETE|REVIEW_INSUFFICIENT|READBACK_COMPLETE)\b/;
    for (const name of ["implementation.md", "review.md", "review-cases.md", "review-checked.md", "review-full.md", "readback.md"]) {
      const text = readFileSync(join(dir, name), "utf8");
      assert.match(text, /\borch_report\b/, `${name} must instruct the worker to finish with orch_report`);
      assert.doesNotMatch(text, oldMarker, `${name} still carries an old text marker`);
    }
  });
});
