// Tests for bm_next's engine: which checks run, which workers start, what is written to the
// ledger, and where it stops and hands the decision back. The helpers and the workers are
// replaced by scripted answers; the helpers' own rules are tested in framework/helpers/tests.
// The ledger is a real one in a temp folder.

import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, beforeEach, describe, test } from "node:test";

import { CLIENT, ORCHESTRATOR } from "../lib/caller.ts";
import { runPackage } from "../lib/run-package.ts";

const made = [];
let w;

beforeEach(() => {
  const root = mkdtempSync(join(tmpdir(), "run-package-test-"));
  made.push(root);
  mkdirSync(join(root, ".planning", "ledger"), { recursive: true });
  w = { root, route: "low-risk", head: null, handoff: null, review: null, merged: null, calls: [], started: [], told: [], workers: {}, answers: {}, replaces: [] };
});
after(() => {
  for (const dir of made) rmSync(dir, { recursive: true, force: true });
});

const ledgerFile = () => join(w.root, ".planning", "ledger", "T1.md");
const ledger = () => (existsSync(ledgerFile()) ? readFileSync(ledgerFile(), "utf8") : "");
const seed = (text) => writeFileSync(ledgerFile(), `# T1\n\n${text}`);
/** The commits the approvals on record are for; null for one given in advance. */
const approvals = () => ledger().split("\n## ").filter((s) => s.startsWith("Merge authorized\n\nscope: pkg/T1 -> main")).map((s) => /^commit: (.*)$/m.exec(s)?.[1] ?? null);
const headings = () => ledger().split("\n").filter((l) => l.startsWith("## ")).map((l) => l.slice(3));

const ok = (stdout = "") => ({ code: 0, stdout, stderr: "" });
const no = (code, stderr) => ({ code, stdout: "", stderr });

// Each check answers as the real helper does, and a pass leaves its record. `w.answers` overrides one.
const helpers = {
  status() {
    const missing = w.handoff !== w.head || !w.head ? "handoff" : w.route === null ? "route" : w.route !== "low-risk" && w.review !== "PASS" ? "review" : null;
    return ok(
      JSON.stringify({
        state: headings().filter((h) => /^[A-Z_]+$/.test(h)).at(-1) ?? null,
        authorized: approvals().some((c) => c === null || c === w.head),
        lapsed: approvals().length > 0 && approvals().every((c) => c !== null && c !== w.head),
        scope: "pkg/T1 -> main", head: w.head, route: w.route, reason: "risk tier X", report: "r/T1.md", review: w.review, missing, merged: w.merged, replaces: w.replaces,
      }),
    );
  },
  handoff() {
    const answer = w.answers.handoff ?? ok("ok result: x\ncheck_report: ready");
    if (answer.code === 0) w.handoff = w.head;
    return answer;
  },
  compareReview: () => w.answers.compareReview ?? ok("review_snapshot: unchanged"),
  recordReview() {
    if (w.answers.recordReview) return w.answers.recordReview;
    const verdict = Object.values(w.workers).at(-1).result.outcome.toUpperCase();
    w.review = verdict;
    return ok(`record_review: ${verdict} T1 at 0123456`);
  },
  prepareFolder: () => ok(JSON.stringify({ worktree: "/w/T1" })),
  ownWork: () => ok(JSON.stringify({ merging: true, refused: null, ...w.answers.takeBase })),
  merge: () => w.answers.merge ?? ok("MERGED: T1 COMMIT=abc123"),
};

const deps = {
  caller: ORCHESTRATOR,
  async run(step, args = []) {
    if (step !== "status") w.calls.push([step, ...args].join(" "));
    return helpers[step]();
  },
  async see(d) {
    return w.workers[d.agent] ?? { agent: "gone", result: null };
  },
  async start(a) {
    w.started.push(a);
    if (w.answers.start) throw new Error(w.answers.start);
    w.workers[a.agent] = { agent: "working", result: null };
    return `dispatched ${a.agent}`;
  },
  async tell(d, message) {
    w.told.push([d.agent, message]);
    if (w.answers.tell) throw new Error(w.answers.tell);
    w.workers[d.agent] = { agent: "working", result: null };
  },
};

const call = (params = {}) => runPackage({ cwd: w.root, id: "T1", ...params }, deps);
/** The last worker reports; an implementation leaves a new commit unless told otherwise. */
function reports(outcome, { reason = null, commit = outcome === "ready" } = {}) {
  const [agent] = Object.entries(w.workers).at(-1);
  w.workers[agent] = { agent: "idle", result: { outcome, reason } };
  if (commit) Object.assign(w, { head: `commit${w.started.length}`, review: null });
}
const agents = () => w.started.map((a) => a.agent);
const checks = () => w.calls.map((c) => c.split(" ")[0]);
const APPROVED = { mergeApproval: "merge it when the checks pass" };

/** A package whose executor has just reported ready. */
async function ready(route = "low-risk") {
  w.route = route;
  if (route === "high-risk") seed("## Plan checked\n\nresult: match\n");
  await call();
  reports("ready");
}
/** A package whose reviewer has just reported. */
async function reviewed(outcome, route = "medium-risk", why) {
  await ready(route);
  await call();
  reports(outcome, why);
}

describe("a client agent, which has no workers", () => {
  const client = { ...deps, caller: CLIENT, see: async (d) => w.workers[d.agent] ?? { agent: d.own ? "own" : "unknown", result: null } };
  const ask = (params = {}) => runPackage({ cwd: w.root, id: "T1", ...params }, client);

  test("it writes the code itself on the medium-risk route, and only the review is started", async () => {
    w.route = "medium-risk";
    const { outcome, text } = await ask();
    assert.equal(outcome, "own_work");
    assert.match(text, /\/w\/T1.*do not commit\.\nNEXT: run `bm next T1 --done/);
    assert.match(ledger(), /worker: the client agent itself/);
    w.workers.t1_executor = { agent: "own", result: { outcome: "ready" } };
    w.head = "commit1";
    assert.equal((await ask()).outcome, "started");
    assert.deepEqual(agents(), ["t1_review"]);
  });

  test("high risk starts nothing", async () => {
    w.route = "high-risk";
    const { outcome, text } = await ask();
    assert.equal(outcome, "blocked");
    assert.match(text, /needs the orchestrator/);
    assert.deepEqual([w.started, w.calls, headings()], [[], [], []]);
  });

  test("a fix handed in without a change is asked for again", async () => {
    w.route = "medium-risk";
    await ask();
    w.workers.t1_executor = { agent: "own", result: { outcome: "ready" } };
    w.head = "commit1";
    await ask();
    w.workers.t1_review = { agent: "unknown", result: { outcome: "fail" } };
    assert.equal((await ask()).outcome, "review_failed");
    w.workers.t1_executor2 = { agent: "own", result: null };
    assert.match((await ask()).text, /fix cycle 1: fix only the findings in r\/T1-review1\.md/);
    w.workers.t1_executor2.result = { outcome: "ready" };
    const { outcome, text } = await ask();
    assert.equal(outcome, "own_work");
    assert.match(text, /no new commit[^]*fix cycle 1[^]*--done/);
  });

  test("after the last fix round the human has to know", async () => {
    w.route = "medium-risk";
    seed("## Fix cycle 1\n\ncommit: old\nfindings: r/T1-review1.md\n");
    Object.assign(w, { head: "commit2", handoff: "commit2", review: "FAIL" });
    w.workers.t1_executor2 = { agent: "own", result: { outcome: "ready" } };
    writeFileSync(join(w.root, ".planning", "ledger", "T1.lanes.json"), JSON.stringify({ implementation: { n: 2, agent: "t1_executor2", task: "t", report: "r/T1.md", cycle: 1, head: "commit1", armedAt: 0, returned: 0, own: "/w/T1" } }));
    const { outcome, text } = await ask();
    assert.equal(outcome, "blocked");
    assert.match(text, /still fails after 1 fix cycle[^]*NEXT: tell the human/);
  });
});

describe("a delivery, one call after each report", () => {
  test("low risk: start, then check, accept, merge and record", async () => {
    assert.equal((await call()).outcome, "started");
    reports("ready");
    assert.equal((await call(APPROVED)).outcome, "integrated");
    assert.deepEqual(agents(), ["t1_executor"]);
    assert.deepEqual(checks(), ["handoff", "merge"]);
    assert.deepEqual(headings(), ["IMPLEMENTING", "Merge authorized", "ACCEPTED", "INTEGRATED"]);
    assert.match(ledger(), /scope: pkg\/T1 -> main\nhuman: merge it when the checks pass/);
    assert.match(ledger(), /commit: abc123/);
  });

  for (const route of ["medium-risk", "high-risk"]) {
    test(`low risk raised to ${route} by the handoff check: the same call starts a reviewer`, async () => {
      await ready();
      const handoff = helpers.handoff;
      helpers.handoff = () => ((w.route = route), handoff());
      try {
        assert.equal((await call(APPROVED)).outcome, "started");
      } finally {
        helpers.handoff = handoff;
      }
      assert.deepEqual(agents(), ["t1_executor", "t1_review"]);
      assert.deepEqual(checks(), ["handoff"], "nothing is merged before the review");
      reports("pass");
      assert.equal((await call()).outcome, "integrated");
    });
  }

  test("medium risk with a failed review: the caller never gives a cycle, a path or a name", async () => {
    await reviewed("fail");
    const failed = await call();
    assert.equal(failed.outcome, "review_failed");
    assert.match(failed.text, /r\/T1-review1\.md/);
    assert.equal(w.started.length, 2, "the findings are read before a fix starts");

    assert.equal((await call()).outcome, "started");
    assert.deepEqual(w.started[2], {
      work: "implementation", agent: "t1_executor2", task: "T1-EXECUTOR2", tabLabel: "t1 - executor 2", report: "r/T1.md",
      fixCycle: 1, findings: "r/T1-review1.md",
    });
    assert.match(ledger(), /## Fix cycle 1\n\ncommit: commit1\nfindings: r\/T1-review1\.md/);

    reports("ready");
    assert.equal((await call()).outcome, "started");
    assert.equal(w.started[3].findings, "r/T1-review1.md", "the re-review checks the recorded findings");
    assert.equal(w.started[3].report, "r/T1-review2.md");
    assert.ok(w.calls.includes("handoff --re-review"));

    reports("pass");
    assert.equal((await call(APPROVED)).outcome, "integrated");
    assert.deepEqual(headings(), [
      "IMPLEMENTING", "REVIEWING", "Fix cycle 1", "Merge authorized", "Loop stopped", "ACCEPTED", "INTEGRATED",
    ]);
    assert.match(ledger(), /## Loop stopped\n\nreason: completed/);
  });

  test("high risk: the read-back comes first and is written down", async () => {
    w.route = "high-risk";
    await call();
    assert.deepEqual(agents(), ["t1_readback"]);
    reports("match");
    await call();
    assert.deepEqual(agents(), ["t1_readback", "t1_executor"]);
    assert.match(ledger(), /## Plan checked\n\nresult: match\nread-back: r\/T1-readback1\.md/);
  });
});

describe("calling it again is safe", () => {
  test("while a worker is busy it starts nothing", async () => {
    await call();
    const before = ledger();
    const again = await call();
    assert.equal(again.outcome, "waiting");
    assert.match(again.text, /orch_wait/);
    assert.equal(w.started.length, 1);
    assert.equal(ledger(), before);
  });

  test("an idle worker that reported nothing is named as such", async () => {
    await call();
    w.workers.t1_executor.agent = "idle";
    assert.match((await call()).text, /idle and has not reported/);
  });

  test("a worker that vanished is replaced under a new name", async () => {
    await call();
    w.workers = {};
    await call();
    assert.deepEqual(agents(), ["t1_executor", "t1_executor2"]);
    assert.deepEqual(headings(), ["IMPLEMENTING"]);
  });

  test("a fix that could not start is the same cycle next time", async () => {
    await reviewed("fail");
    await call();
    w.answers.start = "provider is not ready";
    await assert.rejects(call(), /provider is not ready/);
    delete w.answers.start;
    await call();
    assert.equal(w.started.at(-1).fixCycle, 1);
    assert.equal(w.started.at(-1).findings, "r/T1-review1.md");
    assert.equal(headings().filter((h) => h.startsWith("Fix cycle")).length, 1);
  });

  describe("the report in a fix cycle", () => {
    const report = () => join(w.root, "r", "T1.md");
    const write = (text) => (mkdirSync(join(w.root, "r"), { recursive: true }), writeFileSync(report(), text));
    const read = () => readFileSync(report(), "utf8");
    async function fixStarted() {
      await reviewed("fail");
      write("C1 shown by test a\n");
      await call();
      await call();
    }

    test("the fixing worker starts without the earlier report and hands in with it", async () => {
      await fixStarted();
      assert.equal(existsSync(report()), false, "an old report must not pass for the worker's own");
      write("## Addressed findings\n\nfixed\n");
      reports("ready");
      await call();
      assert.match(read(), /^## Addressed findings\n\nfixed\n[^]*before fix cycle 1[^]*C1 shown by test a\n$/);
    });

    test("a report sent back is completed again, once", async () => {
      await fixStarted();
      write("first try\n");
      reports("ready");
      w.answers.handoff = no(1, "FAIL claims: x");
      await call();
      reports("ready");
      await call();
      assert.equal(read().match(/C1 shown/g).length, 1, "a report that was left as it is does not grow");
      write("second try\n");
      reports("ready");
      delete w.answers.handoff;
      await call();
      assert.match(read(), /^second try\n[^]*C1 shown by test a\n$/);
    });

    test("a worker that takes over in the same cycle does not lose the earlier report", async () => {
      await fixStarted();
      write("half done\n");
      w.workers = {};
      await call();
      write("fixed\n");
      reports("ready");
      await call();
      assert.match(read(), /^fixed\n[^]*C1 shown by test a\n$/);
      assert.doesNotMatch(read(), /half done/);
    });

    test("a second fix cycle carries both earlier reports", async () => {
      await reviewed("fail", "high-risk");
      write("C1 shown by test a\n");
      await call();
      await call();
      write("first fix\n");
      reports("ready");
      await call();
      reports("fail");
      await call();
      await call();
      write("second fix\n");
      reports("ready");
      await call();
      assert.match(read(), /^second fix\n[^]*first fix\n[^]*C1 shown by test a\n$/);
      assert.equal(read().match(/C1 shown/g).length, 1);
    });
  });

  test("checks recorded at this commit are not run again, even without a record of the worker", async () => {
    Object.assign(w, { route: "medium-risk", head: "h", handoff: "h", review: "PASS" });
    assert.equal((await call(APPROVED)).outcome, "integrated");
    assert.deepEqual(checks(), ["merge"]);
    assert.deepEqual(agents(), []);
  });

  test("a merge that was never recorded is recorded, not repeated", async () => {
    Object.assign(w, { head: "h", handoff: "h", merged: "abc123" });
    seed("## ACCEPTED\n\nx\n");
    assert.equal((await call()).outcome, "integrated");
    assert.deepEqual(checks(), []);
    assert.match(ledger(), /## INTEGRATED\n\nscope: pkg\/T1 -> main\ncommit: abc123/);
  });

  test("a finished package is left alone", async () => {
    seed("## INTEGRATED\n\ndone\n");
    const before = ledger();
    assert.equal((await call(APPROVED)).outcome, "integrated");
    assert.equal(ledger(), before);
  });
});

describe("the human's approval", () => {
  test("without it the package is accepted and waits; a second call writes nothing more", async () => {
    await ready();
    const waiting = await call();
    assert.equal(waiting.outcome, "needs_approval");
    assert.match(waiting.text, /pkg\/T1 -> main/);
    assert.deepEqual(headings(), ["IMPLEMENTING", "ACCEPTED", "AWAITING_INTEGRATION"]);
    const before = ledger();
    assert.equal((await call({ mergeApproval: "  " })).outcome, "needs_approval");
    assert.equal(ledger(), before);
    assert.equal((await call(APPROVED)).outcome, "integrated");
  });

  test("given early it is written down, so nobody has to ask again", async () => {
    assert.equal((await call(APPROVED)).outcome, "started");
    assert.match(ledger(), /## Merge authorized\n\nscope: pkg\/T1 -> main\nhuman: merge it when the checks pass/);
    reports("ready");
    assert.equal((await call()).outcome, "integrated");
  });

  /** The human approved commit1; then the executor was sent back and changed the code. */
  async function changedAfterApproval() {
    await ready();
    await call();
    w.answers.merge = no(3, "merge_package: main tree is not clean");
    await call(APPROVED);
    w.answers.merge = undefined;
    assert.deepEqual(approvals(), ["commit1"]);
    await call({ message: "use a shorter name" });
    reports("ready");
    w.head = "commit2";
  }

  test("given for finished code it is for that commit; new code needs a new one", async () => {
    await changedAfterApproval();
    const asked = await call();
    assert.equal(asked.outcome, "needs_approval");
    assert.match(asked.text, /changed after/);
    assert.equal((await call({ mergeApproval: "yes, that too" })).outcome, "integrated");
    assert.deepEqual(approvals(), ["commit1", "commit2"]);
  });

  test("the old words, passed again before the new code is accepted, do not count", async () => {
    await changedAfterApproval();
    assert.equal((await call(APPROVED)).outcome, "needs_approval");
    assert.deepEqual(approvals(), ["commit1"]);
  });

  test("words about the accepted code, passed only after it changed, are for neither the new code nor whatever comes", async () => {
    await ready();
    await call();
    await call({ message: "use a shorter name" });
    reports("ready");
    w.head = "commit2";
    const asked = await call(APPROVED);
    assert.equal(asked.outcome, "needs_approval");
    assert.match(asked.text, /not recorded/);
    assert.match(asked.text, /changed .*since the package was accepted/i);
    assert.match(asked.text, /tell (?:the human|them) what changed/i);
    assert.match(asked.text, /ask (?:the human|them) again about the finished code/i);
    assert.doesNotMatch(asked.text, /once it is accepted/i);
    assert.deepEqual(approvals(), []);
    assert.equal((await call({ mergeApproval: "yes, that too" })).outcome, "integrated");
    assert.deepEqual(approvals(), ["commit2"]);
  });

  test("medium risk after a new commit: words sent while checks and review run again are not recorded; words after the new acceptance merge", async () => {
    await reviewed("pass");
    assert.equal((await call()).outcome, "needs_approval");
    w.workers.t1_executor = { agent: "idle", result: { outcome: "ready", reason: null } };
    Object.assign(w, { head: "commit2", review: null });

    const early = await call(APPROVED);
    assert.equal(early.outcome, "started");
    assert.match(early.text, /not recorded/);
    assert.match(early.text, /changed .*since the package was accepted/i);
    assert.match(early.text, /tell (?:the human|them) what changed/i);
    assert.match(early.text, /ask (?:the human|them) again about the finished code/i);
    assert.deepEqual(approvals(), [], "no approval without a commit");

    reports("pass");
    assert.equal((await call()).outcome, "needs_approval");
    assert.equal((await call(APPROVED)).outcome, "integrated");
    assert.deepEqual(approvals(), ["commit2"]);
  });

  test("words sent while the executor is changing the code are not recorded, and the reply says so", async () => {
    await ready();
    assert.equal((await call()).outcome, "needs_approval");
    assert.equal((await call({ message: "use a shorter name" })).outcome, "waiting");
    const during = await call(APPROVED);
    assert.equal(during.outcome, "waiting");
    assert.match(during.text, /not recorded/);
    assert.match(during.text, /changed .*since the package was accepted/i);
    assert.match(during.text, /tell (?:the human|them) what changed/i);
    assert.match(during.text, /ask (?:the human|them) again about the finished code/i);
    assert.doesNotMatch(during.text, /once it is accepted/i);
    assert.equal((during.text.match(/not recorded/gi) ?? []).length, 1, "said once, not twice");
    assert.deepEqual(approvals(), []);
  });

  test("words rejected in a call that then accepts again: the needs_approval reply is true and said once", async () => {
    w.route = "medium-risk";
    await call();
    reports("ready");
    assert.equal((await call()).outcome, "started");
    reports("pass");
    assert.equal((await call()).outcome, "needs_approval");

    w.answers.merge = no(3, "merge_package: main tree is not clean");
    assert.equal((await call(APPROVED)).outcome, "merge_failed");
    w.answers.merge = undefined;
    assert.deepEqual(approvals(), ["commit1"]);

    assert.equal((await call({ message: "use a shorter name" })).outcome, "waiting");
    w.workers.t1_executor = { agent: "idle", result: { outcome: "ready", reason: null } };
    Object.assign(w, { head: "commit2", review: null });
    assert.equal((await call()).outcome, "started");
    reports("pass");

    const late = await call(APPROVED);
    assert.equal(late.outcome, "needs_approval");
    assert.match(late.text, /not recorded/);
    assert.match(late.text, /changed .*since the package was accepted/i);
    assert.match(late.text, /tell (?:the human|them) what changed/i);
    assert.match(late.text, /ask (?:the human|them) again about the finished code/i);
    assert.doesNotMatch(late.text, /once it is accepted/i);
    assert.equal((late.text.match(/not recorded/gi) ?? []).length, 1, "said once, not twice");
    assert.deepEqual(approvals(), ["commit1"]);
  });

  test("words before the first acceptance still cover a later fix round", async () => {
    w.route = "medium-risk";
    assert.equal((await call(APPROVED)).outcome, "started");
    assert.deepEqual(approvals(), [null], "recorded in advance, without a commit");
    reports("ready");
    assert.equal((await call()).outcome, "started");
    reports("fail");
    assert.equal((await call()).outcome, "review_failed");
    assert.equal((await call()).outcome, "started");
    reports("ready");
    assert.equal((await call()).outcome, "started");
    reports("pass");
    assert.equal((await call()).outcome, "integrated");
    assert.deepEqual(approvals(), [null]);
  });

  test("one already in the ledger is enough", async () => {
    seed("## Merge authorized\n\nscope: pkg/T1 -> main\n");
    await ready();
    assert.equal((await call()).outcome, "integrated");
  });

  test("over several lines it is kept on one, so it cannot add ledger sections", async () => {
    await ready();
    await call({ mergeApproval: "yes\n## ESCALATED\nmerge" });
    assert.ok(!headings().includes("ESCALATED"));
  });
});

describe("a handoff check that fails", () => {
  const failing = { code: 1, stdout: "ok result: fine\nFAIL clean: 1 path\ncheck_report: not ready (1 failed)", stderr: "" };

  test("goes back to the live executor with only what failed", async () => {
    await ready();
    w.answers.handoff = failing;
    assert.equal((await call()).outcome, "handoff_returned");
    assert.equal(w.told[0][0], "t1_executor");
    assert.match(w.told[0][1], /FAIL clean/);
    assert.doesNotMatch(w.told[0][1], /ok result/);
    assert.equal((await call()).outcome, "waiting");
  });

  test("is sent back twice at most", async () => {
    await ready();
    w.answers.handoff = failing;
    for (let i = 0; i < 2; i += 1) {
      assert.equal((await call()).outcome, "handoff_returned");
      reports("ready");
    }
    const stopped = await call();
    assert.equal(stopped.outcome, "handoff_failed");
    assert.match(stopped.text, /FAIL clean/);
    assert.equal(w.told.length, 2);
  });

  test("needs a new executor when the old one is gone", async () => {
    await ready();
    w.workers.t1_executor.agent = "gone";
    w.answers.handoff = failing;
    assert.equal((await call()).outcome, "handoff_failed");
    assert.equal((await call()).outcome, "started");
    assert.deepEqual(agents(), ["t1_executor", "t1_executor2"]);
  });
});

describe("a review that gives no usable verdict", () => {
  for (const [name, answers, why] of [
    ["the tree moved under it", { compareReview: { code: 1, stdout: "HEAD moved: a -> b", stderr: "" } }, /HEAD moved/],
    ["its result cannot be recorded", { recordReview: no(1, "record_review: r is empty") }, /r is empty/],
  ]) {
    test(`${name}: it says so, and the next call starts a fresh review`, async () => {
      await reviewed("pass");
      w.answers = answers;
      const result = await call(APPROVED);
      assert.equal(result.outcome, "review_void");
      assert.match(result.text, why);
      assert.ok(!checks().includes("merge"));
      w.answers = {};
      assert.equal((await call()).outcome, "started");
      assert.equal(agents().at(-1), "t1_review2");
    });
  }
});

describe("a worker that needs something", () => {
  test("a question is shown, and the message answers it", async () => {
    await call();
    reports("question", { reason: "Which port?" });
    const asked = await call();
    assert.equal(asked.outcome, "question");
    assert.match(asked.text, /Which port\?/);
    assert.equal((await call({ message: "8080" })).outcome, "waiting");
    assert.deepEqual(w.told, [["t1_executor", "8080"]]);
    assert.equal((await call()).outcome, "waiting");
  });

  test("a blocked worker can be told to go on", async () => {
    await call();
    reports("blocked", { reason: "no access" });
    const blocked = await call();
    assert.equal(blocked.outcome, "blocked");
    assert.match(blocked.text, /no access/);
    await call({ message: "access is there now" });
    assert.equal(w.told.length, 1);
  });

  test("a message that did not arrive leaves the question open", async () => {
    await call();
    reports("question", { reason: "Which port?" });
    w.answers.tell = "agent_not_ready";
    await assert.rejects(call({ message: "8080" }), /agent_not_ready/);
    assert.equal((await call()).outcome, "question");
  });

  test("a message never reaches the executor of a package that is closed", async () => {
    await ready();
    for (const state of ["BLOCKED", "INTEGRATED"]) {
      seed(`## ${state}\n\nx\n`);
      await assert.rejects(call({ message: "go on" }), /no worker/);
    }
    assert.deepEqual(w.told, []);
  });

  test("a message with nobody to read it is refused, and starts nothing", async () => {
    await assert.rejects(call({ message: "hello" }), /no worker/);
    assert.deepEqual(agents(), []);
  });
});

describe("a branch that does not go together with its base", () => {
  const problems = { "a conflict": no(4, "merge_package: CONFLICT T1: a.py"), "a check that fails after the merge": no(5, "merge_package: regression after merge: make test") };
  /** An accepted package whose merge failed once. */
  async function clash(problem, before = () => {}) {
    await ready();
    before();
    w.answers.merge = problem;
    const result = await call(APPROVED);
    w.answers.merge = undefined;
    return result;
  }

  for (const [name, problem] of Object.entries(problems)) {
    test(`${name}: code merges the base into the folder, and the live executor sorts it out`, async () => {
      const result = await clash(problem);
      assert.equal(result.outcome, "merge_failed");
      assert.ok(result.text.includes(problem.stderr));
      assert.deepEqual(w.calls.slice(-2), ["prepareFolder", "ownWork --take-base"]);
      assert.equal(w.told[0][0], "t1_executor");
      assert.ok(w.told[0][1].includes(problem.stderr));
      assert.deepEqual(agents(), ["t1_executor"]);
      reports("ready");
      assert.equal((await call()).outcome, "integrated");
    });

    test(`${name}: a new executor starts when the old one is gone`, async () => {
      const result = await clash(problem, () => (w.workers = { ...w.workers, t1_executor: { ...w.workers.t1_executor, agent: "gone" } }));
      assert.equal(result.outcome, "started");
      assert.ok(result.text.includes(problem.stderr));
      assert.deepEqual(w.calls.slice(-2), ["prepareFolder", "ownWork --take-base"]);
      assert.deepEqual([w.started[1].agent, w.started[1].takesBase], ["t1_executor2", true]);
      assert.equal((await call()).outcome, "waiting", "the same conflict is not run into again");
      reports("ready");
      assert.equal((await call()).outcome, "integrated");
    });
  }

  const goes = (agent) => (w.workers = { ...w.workers, [agent]: { ...w.workers[agent], agent: "gone" } });

  for (const [name, before, second] of [["the new executor", () => goes("t1_executor"), "t1_executor2"], ["the one that was told", () => {}, "t1_executor"]]) {
    test(`when ${name} vanishes before it committed the merge, the next one is told about it as well`, async () => {
      await clash(problems["a conflict"], before);
      goes(second);
      assert.equal((await call()).outcome, "started");
      assert.deepEqual([w.started.at(-1).work, w.started.at(-1).takesBase], ["implementation", true]);
    });
  }

  test("after a fix cycle that next one gets the merge, not the findings that were already fixed", async () => {
    await reviewed("fail");
    await call();
    await call();
    reports("ready");
    await call();
    reports("pass");
    w.answers.merge = problems["a conflict"];
    goes("t1_executor2");
    assert.equal((await call(APPROVED)).outcome, "started");
    goes("t1_executor3");
    await call();
    const { agent, takesBase, findings } = w.started.at(-1);
    assert.deepEqual([agent, takesBase, findings], ["t1_executor4", true, undefined]);
  });

  test("it goes back to the same executor twice at most", async () => {
    await ready();
    w.answers.merge = problems["a conflict"];
    for (let i = 0; i < 2; i++) {
      await call(APPROVED);
      reports("ready");
    }
    assert.match((await call()).text, /2 times already/);
    assert.equal(w.told.length, 2);
  });

  for (const [name, answer, words] of [
    ["the base has nothing new", { merging: false }, /holds all of the base/],
    ["Git refuses to bring the base in", { merging: false, refused: "notes.txt would be overwritten" }, /notes\.txt would be overwritten/],
  ]) {
    test(`${name}: nobody is told that it is in the folder`, async () => {
      w.answers.takeBase = answer;
      const result = await clash(problems["a check that fails after the merge"]);
      assert.equal(result.outcome, "merge_failed");
      assert.match(result.text, words);
      assert.match(result.text, /NEXT: put that right, then call bm_next for T1 again; when the branch has to change, call bm_next with message/);
      assert.deepEqual([w.told, w.started.length], [[], 1]);
      assert.equal((await call()).outcome, "integrated");
    });
  }

  test("nobody is there and the base has nothing new: a package that replaces it can change the branch", async () => {
    w.answers.takeBase = { merging: false };
    const result = await clash(problems["a check that fails after the merge"], () => goes("t1_executor"));
    assert.match(result.text, /may be outside it\.\nNEXT: put that right, then call bm_next for T1 again; when the branch has to change, call bm_open with replaces set to T1\./);
    assert.equal(w.started.length, 1);
  });

  test("the Orchestrator that takes over a half-done merge itself hears about it", async () => {
    await clash(problems["a conflict"]);
    goes("t1_executor");
    const result = await call({ self: true });
    assert.equal(result.outcome, "own_work");
    assert.match(result.text, /The other side is merged into your folder/);
  });

  test("a refusal that is not about the branch starts and tells nobody", async () => {
    const result = await clash(no(3, "merge_package: main tree is not clean"));
    assert.equal(result.outcome, "merge_failed");
    assert.deepEqual([w.told, w.started.length], [[], 1]);
  });
});

describe("it stops for a decision", () => {
  test("when a worker reported a fix ready without a commit and left, and the next call starts a new one", async () => {
    await reviewed("fail");
    await call();
    await call();
    reports("ready", { commit: false });
    w.workers.t1_executor2.agent = "gone";
    const stopped = await call();
    assert.equal(stopped.outcome, "blocked");
    assert.match(stopped.text, /no new commit[^]*t1_executor2 is gone\. NEXT: call bm_next again/);
    assert.equal((await call()).outcome, "started");
    assert.equal(w.started.at(-1).fixCycle, 1);
  });

  test("after the last fix cycle of the route", async () => {
    await reviewed("fail");
    await call();
    await call();
    reports("ready");
    await call();
    reports("fail");
    await call();
    const stopped = await call();
    assert.equal(stopped.outcome, "blocked");
    assert.match(stopped.text, /1 fix cycle/);
    assert.equal(w.started.length, 4);
  });

  test("when the packages it replaces used up the fix cycles, each counted from its own ledger", async () => {
    const cycle = (n) => `## Fix cycle ${n}\n\ncommit: old\nfindings: f.md\n\n`;
    writeFileSync(join(w.root, ".planning", "ledger", "T0.md"), `# T0\n\n${cycle(1)}${cycle(2)}`);
    writeFileSync(join(w.root, ".planning", "ledger", "S9.md"), `# S9\n\n${cycle(1)}`);
    w.replaces = ["T0", "S9"];
    await reviewed("fail", "high-risk");
    assert.equal((await call()).outcome, "review_failed");
    const stopped = await call();
    assert.equal(stopped.outcome, "blocked");
    assert.match(stopped.text, /3 fix cycle/);
    assert.deepEqual(agents(), ["t1_executor", "t1_review"]);
  });

  test("on a route nobody can tell", async () => {
    w.route = null;
    assert.equal((await call()).outcome, "blocked");
    assert.equal(ledger(), "");
  });

  test("on a package marked blocked or escalated", async () => {
    for (const state of ["BLOCKED", "ESCALATED"]) {
      seed(`## ${state}\n\nwhy\n`);
      const { outcome, text } = await call(APPROVED);
      assert.equal(outcome, "blocked");
      assert.match(text, new RegExp(`the ledger says ${state}; settle that, then append .* with ledger_add`));
      assert.deepEqual(headings(), [state]);
    }
  });

  test("when a check passes but leaves no record", async () => {
    await ready();
    w.answers.handoff = ok("check_report: ready");
    const status = helpers.status;
    helpers.status = () => ok(JSON.stringify({ ...JSON.parse(status().stdout), missing: "handoff" }));
    try {
      const result = await call();
      assert.equal(result.outcome, "blocked");
      assert.match(result.text, /not recorded/);
    } finally {
      helpers.status = status;
    }
  });
});

test("a helper that cannot run is an error, not a failed check", async () => {
  await ready("medium-risk");
  w.answers.handoff = no(2, "package_file: no such package");
  await assert.rejects(call(), /no such package/);
  assert.deepEqual(headings(), ["IMPLEMENTING"]);
});
