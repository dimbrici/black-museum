// Tests for the finish step: which checks run, what is written to the ledger, and where it
// stops and hands the decision back. The helpers are replaced by scripted answers; their own
// rules are tested in framework/helpers/tests. The ledger is a real one in a temp folder.

import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, beforeEach, describe, test } from "node:test";

import { finishPackage } from "../lib/orch-finish.ts";

const made = [];
let root;
let calls;

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "orch-finish-test-"));
  made.push(root);
  mkdirSync(join(root, ".planning", "ledger"), { recursive: true });
  calls = [];
});
after(() => {
  for (const dir of made) rmSync(dir, { recursive: true, force: true });
});

const ledgerFile = () => join(root, ".planning", "ledger", "T1.md");
const ledger = () => (existsSync(ledgerFile()) ? readFileSync(ledgerFile(), "utf8") : "");
const headings = () => ledger().split("\n").filter((l) => l.startsWith("## ")).map((l) => l.slice(3));

const ok = (stdout = "") => ({ code: 0, stdout, stderr: "" });
const no = (code, stderr) => ({ code, stdout: "", stderr });

/**
 * A package whose worker reported. `world` says what each check answers; a check that passes
 * leaves its record, as the real helpers do.
 */
function finish(world = {}, params = {}) {
  const records = { handoff: world.handoffRecorded ?? false, review: world.reviewRecorded ?? null };
  const route = () => (world.route === undefined ? "low-risk" : world.route);
  // As merge_package.py --status answers it.
  const missing = () => {
    if (!records.handoff) return "handoff";
    if (route() === null) return "route";
    return route() !== "low-risk" && records.review !== "PASS" ? "review" : null;
  };
  const helpers = {
    status: () => {
      const states = headings().filter((h) => /^[A-Z_]+$/.test(h));
      return ok(
        JSON.stringify({
          state: states.at(-1) ?? null,
          authorized: ledger().includes("## Merge authorized\n\nscope: pkg/T1 -> main"),
          scope: "pkg/T1 -> main",
          head: "0123456789abcdef",
          route: route(),
          reason: "risk tier LOW",
          report: "/r/T1.md",
          review: records.review,
          missing: missing(),
          merged: world.merged ?? null,
        }),
      );
    },
    handoff: () => {
      const answer = world.handoff ?? ok("ok result: x\ncheck_report: ready");
      if (answer.code === 0) records.handoff = true;
      return answer;
    },
    compareReview: () => world.compare ?? ok("review_snapshot: unchanged (2 files)"),
    recordReview: () => {
      const answer = world.record ?? ok("record_review: PASS T1 at 0123456");
      if (answer.code === 0) records.review = answer.stdout.split(" ")[1];
      return answer;
    },
    merge: () => world.merge ?? ok("MERGED: T1 COMMIT=abc123"),
  };
  const run = async (step, args = []) => {
    calls.push([step, ...args].join(" "));
    return helpers[step]();
  };
  const review = "review" in world ? world.review : { snapshot: "/s.json", reviewFile: "/r/T1-review.md" };
  return finishPackage({ cwd: root, id: "T1", ...params }, { run, lastReview: () => review });
}

const steps = () => calls.map((c) => c.split(" ")[0]).filter((c) => c !== "status");
const APPROVED = { mergeApproval: "merge it when the checks pass" };

describe("a package that is ready", () => {
  test("low risk: one call checks, accepts, merges and records it", async () => {
    const result = await finish({}, APPROVED);
    assert.equal(result.outcome, "integrated");
    assert.deepEqual(steps(), ["handoff", "merge"]);
    assert.deepEqual(headings(), ["ACCEPTED", "Merge authorized", "INTEGRATED"]);
    assert.match(ledger(), /scope: pkg\/T1 -> main\nhuman: merge it when the checks pass/);
    assert.match(ledger(), /commit: abc123/);
  });

  test("medium risk: the review is proved and recorded before the merge", async () => {
    const result = await finish({ route: "medium-risk" }, APPROVED);
    assert.equal(result.outcome, "integrated");
    assert.deepEqual(steps(), ["handoff", "compareReview", "recordReview", "merge"]);
  });

  test("checks already recorded at this commit are not run again", async () => {
    await finish({ route: "medium-risk", handoffRecorded: true, reviewRecorded: "PASS" }, APPROVED);
    assert.deepEqual(steps(), ["merge"]);
  });

  test("an approval already in the ledger is enough", async () => {
    writeFileSync(ledgerFile(), "# T1\n\n## Merge authorized\n\nscope: pkg/T1 -> main\n");
    assert.equal((await finish()).outcome, "integrated");
  });

  test("a merge that was never recorded is recorded, not repeated", async () => {
    writeFileSync(ledgerFile(), "# T1\n\n## ACCEPTED\n\nx\n");
    const result = await finish({ merged: "abc123" });
    assert.equal(result.outcome, "integrated");
    assert.deepEqual(steps(), []);
    assert.equal(headings().at(-1), "INTEGRATED");
    assert.match(ledger(), /commit: abc123/);
  });

  test("a finished package is left alone", async () => {
    writeFileSync(ledgerFile(), "# T1\n\n## INTEGRATED\n\ndone\n");
    const before = ledger();
    assert.equal((await finish({}, APPROVED)).outcome, "integrated");
    assert.deepEqual(steps(), []);
    assert.equal(ledger(), before);
  });
});

describe("it stops and hands the decision back", () => {
  test("without the human's approval it accepts, but does not merge", async () => {
    const result = await finish();
    assert.equal(result.outcome, "needs_approval");
    assert.match(result.text, /pkg\/T1 -> main/);
    assert.deepEqual(steps(), ["handoff"]);
    assert.deepEqual(headings(), ["ACCEPTED", "AWAITING_INTEGRATION"]);
  });

  test("called again while waiting, it writes nothing more", async () => {
    await finish();
    const before = ledger();
    assert.equal((await finish({ handoffRecorded: true })).outcome, "needs_approval");
    assert.equal(ledger(), before);
  });

  test("the approval that arrives later merges it", async () => {
    await finish();
    assert.equal((await finish({ handoffRecorded: true }, APPROVED)).outcome, "integrated");
    assert.deepEqual(headings(), ["ACCEPTED", "AWAITING_INTEGRATION", "Merge authorized", "INTEGRATED"]);
  });

  test("a failed handoff check lists only what failed and writes nothing", async () => {
    const handoff = { code: 1, stdout: "ok result: fine\nFAIL clean: 1 path\ncheck_report: not ready (1 failed)", stderr: "" };
    const result = await finish({ handoff }, APPROVED);
    assert.equal(result.outcome, "handoff_failed");
    assert.match(result.text, /FAIL clean/);
    assert.doesNotMatch(result.text, /ok result/);
    assert.equal(ledger(), "");
  });

  test("a reviewed route without a review asks for one", async () => {
    const result = await finish({ route: "medium-risk", review: null }, APPROVED);
    assert.equal(result.outcome, "needs_review");
    assert.match(result.text, /risk tier LOW/);
    assert.equal(ledger(), "");
  });

  test("a review of a tree that moved does not count", async () => {
    const result = await finish({ route: "medium-risk", compare: { code: 1, stdout: "HEAD moved: a -> b", stderr: "" } }, APPROVED);
    assert.equal(result.outcome, "needs_review");
    assert.match(result.text, /HEAD moved/);
    assert.deepEqual(steps(), ["handoff", "compareReview"]);
  });

  test("a review without a verdict is reported as it is", async () => {
    const result = await finish({ route: "medium-risk", record: no(1, "record_review: result file not found") }, APPROVED);
    assert.equal(result.outcome, "needs_review");
    assert.match(result.text, /result file not found/);
  });

  test("a FAIL review never reaches the merge", async () => {
    for (const world of [{ record: ok("record_review: FAIL T1 at 0123456") }, { reviewRecorded: "FAIL", handoffRecorded: true }]) {
      const result = await finish({ route: "medium-risk", ...world }, APPROVED);
      assert.equal(result.outcome, "review_failed");
      assert.ok(!steps().includes("merge"));
      assert.equal(ledger(), "");
    }
  });

  test("a route nobody can tell stops it", async () => {
    const result = await finish({ route: null }, APPROVED);
    assert.equal(result.outcome, "blocked");
    assert.equal(ledger(), "");
  });

  test("a package marked blocked or escalated is not quietly accepted", async () => {
    for (const state of ["BLOCKED", "ESCALATED"]) {
      writeFileSync(ledgerFile(), `# T1\n\n## ${state}\n\nwhy\n`);
      assert.equal((await finish({}, APPROVED)).outcome, "blocked");
      assert.deepEqual(headings(), [state]);
    }
  });

  test("a refused merge keeps the reason and is not recorded as integrated", async () => {
    const result = await finish({ merge: no(4, "merge_package: CONFLICT T1: a.py -- hand back to the executor") }, APPROVED);
    assert.equal(result.outcome, "merge_failed");
    assert.match(result.text, /CONFLICT T1/);
    assert.deepEqual(headings(), ["ACCEPTED", "Merge authorized"]);
  });
});

describe("a package that needed a fix cycle", () => {
  const seed = () => writeFileSync(ledgerFile(), "# T1\n\n## Fix cycle 1\n\nfinding 1\n");

  test("the handoff check runs as a re-review, and the loop is closed before acceptance", async () => {
    seed();
    const result = await finish({ route: "medium-risk" }, APPROVED);
    assert.equal(result.outcome, "integrated");
    assert.ok(calls.includes("handoff --re-review"));
    assert.deepEqual(headings(), ["Fix cycle 1", "Loop stopped", "ACCEPTED", "Merge authorized", "INTEGRATED"]);
    assert.match(ledger(), /## Loop stopped\n\nreason: completed/);
  });

  test("a fix cycle opened after acceptance is closed before anything is merged", async () => {
    writeFileSync(ledgerFile(), "# T1\n\n## ACCEPTED\n\nx\n\n## Fix cycle 1\n\ny\n");
    assert.equal((await finish({}, APPROVED)).outcome, "integrated");
    assert.deepEqual(headings().slice(2), ["Loop stopped", "ACCEPTED", "Merge authorized", "INTEGRATED"]);
  });

  test("a loop someone already stopped is not stopped twice", async () => {
    writeFileSync(ledgerFile(), "# T1\n\n## Fix cycle 1\n\nx\n\n## Loop stopped\n\nreason: completed\n");
    await finish({}, APPROVED);
    assert.equal(headings().filter((h) => h === "Loop stopped").length, 1);
  });
});

test("an approval over several lines is kept on one, so it cannot add ledger sections", async () => {
  await finish({}, { mergeApproval: "yes\n## ESCALATED\nmerge" });
  assert.deepEqual(headings(), ["ACCEPTED", "Merge authorized", "INTEGRATED"]);
});

test("a helper that cannot run is an error, not a failed check", async () => {
  const broken = no(2, "package_file: no such package");
  await assert.rejects(finish({ handoff: broken }, APPROVED), /no such package/);
  await assert.rejects(finish({ route: "medium-risk", compare: broken }, APPROVED), /no such package/);
  await assert.rejects(finish({ route: "medium-risk", record: broken }, APPROVED), /no such package/);
  assert.equal(ledger(), "");
});

test("an empty approval is no approval", async () => {
  assert.equal((await finish({}, { mergeApproval: "  " })).outcome, "needs_approval");
});
