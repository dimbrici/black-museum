// Tests for lib/built-brief.mjs: which dispatches get a brief built from the
// package file, and the build_brief arguments and output path for them.

import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { briefPlan } from "../lib/built-brief.mjs";

const base = { reportPath: ".planning/reports/P1.md" };
const handWritten = { ...base, briefPath: "b.md", marker: "DONE: P1" };

describe("briefPlan", () => {
  test("implementation builds beside the report", () => {
    const plan = briefPlan({ ...base, role: "implementation", package: "P1" });
    assert.deepEqual(plan, {
      build: true,
      out: ".planning/reports/P1.brief.md",
      args: ["P1", "implementation", "--report", ".planning/reports/P1.md", "--out", ".planning/reports/P1.brief.md"],
    });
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
    assert.deepEqual(briefPlan({ ...handWritten, role: "planning" }), { build: false });
    assert.match(briefPlan({ ...base, role: "planning" }).error, /needs briefPath/);
    assert.match(briefPlan({ ...base, role: "planning", briefPath: "b.md", fixCycle: 1 }).error, /fixCycle, findings and readback/);
  });

  test("other roles name the marker their hand-written brief asks for", () => {
    for (const marker of [undefined, "", "  "]) {
      assert.match(briefPlan({ ...handWritten, role: "planning", marker }).error, /role planning needs marker/);
    }
  });

  test("implementation and reviewer need no marker", () => {
    for (const role of ["implementation", "reviewer"]) {
      assert.equal(briefPlan({ ...base, role, package: "P1" }).error, undefined);
    }
  });
});
