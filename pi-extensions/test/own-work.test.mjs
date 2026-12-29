// One path for all work, end to end: orch_open and orch_run with the real helpers in a real Git
// repo, for work the Orchestrator does itself. Each planted fault must be refused, and leave main
// as it was. Nothing is stubbed except herdr, which own work never needs.

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, beforeEach, describe, test } from "node:test";

import { ORCHESTRATOR } from "../lib/caller.ts";
import { ownFolders, readDispatches } from "../lib/lanes.ts";
import { freshResult } from "../lib/session-turn.mjs";
import { openPackage } from "../lib/open-package.ts";
import { runPackage } from "../lib/run-package.ts";

const FRAMEWORK = join(import.meta.dirname, "..", "..", "framework");
const made = [];
let repo;

const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" }).trim();
const put = (path, text, root = repo) => {
  mkdirSync(dirname(join(root, path)), { recursive: true });
  writeFileSync(join(root, path), text);
};
const helper = (name, ...args) => {
  const res = spawnSync("python3", [join(repo, ".planning/orch/roles", name), repo, ...args], { encoding: "utf8" });
  return { code: res.status, stdout: res.stdout, stderr: res.stderr };
};
const absolute = (path) => (path.startsWith("/") ? path : join(repo, path));

function deps(id) {
  const steps = {
    status: () => helper("merge_package.py", id, "--status"),
    recordGoldfish: ([report]) => helper("record_goldfish.py", id, report),
    handoff: (args) => helper("check_report.py", id, ...args),
    merge: () => helper("merge_package.py", id),
    prepareFolder: () => helper("prepare_worktree.py", id),
    ownWork: (args) => helper("own_work.py", id, ...args),
  };
  return {
    caller: ORCHESTRATOR,
    run: async (step, args = []) => steps[step](args),
    see: async (d) => ({ agent: d.own ? "own" : "gone", result: freshResult(`${absolute(d.report)}.result.json`, d.armedAt)?.result ?? null }),
    start: async () => assert.fail("own work starts no worker"),
    tell: async () => assert.fail("own work has no worker to tell"),
  };
}
const open = (request) =>
  openPackage({ cwd: repo, reportDir: join(dirname(repo), "reports"), words: WORDS, ...request }, {
    caller: ORCHESTRATOR,
    run: async (json) => helper("open_package.py", json),
    see: deps("-").see,
  });
const run = (id, params = {}) => runPackage({ cwd: repo, id, ...params }, deps(id));

const WORDS = ["Please make `add` handle three numbers."];
const SIMPLE = { exact_result: { answer: "yes", quote: "three numbers" }, one_place: { answer: "yes", quote: "make add handle" } };
const NO = { clock: { answer: "no" }, same_moment: { answer: "no" }, cannot_undo: { answer: "no" }, access: { answer: "no" }, ...SIMPLE };
const JOB = {
  objective: "make add handle three numbers",
  risk_answers: NO,
  owned_paths: ["calc.py", "test_calc.py"],
  contract: [{ claim: "add takes three numbers", evidence: "test_calc.py" }],
  checks: ["python3 test_calc.py"],
  specs_none: "no spec covers it",
};
const SHOWN = { C1: "test_calc.py adds 1, 2 and 3" };
const APPROVAL = "commit it and merge it into main";
const GOOD = "def add(a, b, c=0):\n    return a + b + c\n";
const TEST = "from calc import add\nassert add(1, 2) == 3\n";

beforeEach(() => {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "own-work-test-")));
  made.push(root);
  repo = join(root, "app");
  mkdirSync(repo);
  git("init", "-q", "-b", "main");
  git("config", "user.name", "Test");
  git("config", "user.email", "test@example.com");
  git("config", "commit.gpgsign", "false");
  put("calc.py", "def add(a, b):\n    return a + b\n");
  put("test_calc.py", TEST);
  git("add", "-A");
  git("commit", "-qm", "init");
  cpSync(join(FRAMEWORK, "helpers"), join(repo, ".planning/orch/roles"), { recursive: true, filter: (p) => !p.includes("tests") && !p.includes("__pycache__") });
  for (const file of ["models.yaml", "checks.yaml"]) cpSync(join(FRAMEWORK, "roles", file), join(repo, ".planning/orch/roles", file));
});
after(() => {
  for (const dir of made) rmSync(dir, { recursive: true, force: true });
});

const ledger = (id) => readFileSync(join(repo, ".planning/ledger", `${id}.md`), "utf8");
const states = (id) => ledger(id).split("\n").filter((l) => l.startsWith("## ")).map((l) => l.slice(3));

/** Open a package, start on it, and return its id and folder. */
async function begin(changes = {}) {
  const { id } = await open({ ...JOB, ...changes });
  assert.equal((await run(id, { self: true })).outcome, "own_work");
  return { id, folder: ownFolders(repo)[0] };
}
/** Finish with everything given, so only the planted fault can stop it. */
const finish = (id, params = {}) => run(id, { shown: SHOWN, mergeApproval: APPROVAL, ...params });

/** The fault was named, nothing was merged, and the package can still be fixed. */
async function refused(id, result, words) {
  assert.notEqual(result.outcome, "integrated");
  assert.match(result.text, words);
  assert.equal(git("rev-list", "--count", "main"), "1", "main has not moved");
  assert.ok(!states(id).includes("INTEGRATED"));
}

describe("own work, from opening to merge", () => {
  test("three calls, and code writes every fact", async () => {
    const opened = await open(JOB);
    assert.equal(opened.id, "T1");
    const { outcome, text } = await run("T1", { self: true });
    assert.equal(outcome, "own_work");
    const [folder] = ownFolders(repo);
    assert.ok(text.includes(folder));
    put("calc.py", GOOD, folder);
    put("test_calc.py", `${TEST}assert add(1, 2, 3) == 6\n`, folder);
    const done = await finish("T1");
    assert.equal(done.outcome, "integrated", done.text);
    assert.equal(readFileSync(join(repo, "calc.py"), "utf8"), GOOD);
    assert.deepEqual(states("T1"), ["READY", "IMPLEMENTING", "Merge authorized", "ACCEPTED", "INTEGRATED"]);
    assert.match(ledger("T1"), new RegExp(`human: ${APPROVAL}`));
    const today = new Date().toISOString().slice(0, 10);
    assert.equal(ledger("T1").match(new RegExp(`^recorded: ${today}T`, "gm")).length, 5);
    assert.deepEqual(ownFolders(repo), [], "nothing may be edited there any more");
  });

  test("without approval it is accepted and waits", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    assert.equal((await run(id, { shown: SHOWN })).outcome, "needs_approval");
    assert.equal(git("rev-list", "--count", "main"), "1");
    assert.equal((await run(id, { mergeApproval: APPROVAL })).outcome, "integrated");
  });

  test("a small task goes from the request straight to the code, with no contract", async () => {
    const { contract, ...small } = JOB;
    const { id } = await open(small);
    assert.equal((await run(id, { self: true })).outcome, "own_work");
    put("calc.py", GOOD, ownFolders(repo)[0]);
    const silent = await finish(id, { shown: {} });
    assert.match(silent.text, /shown does not say how these were shown: request/);
    const done = await finish(id, { shown: { request: "test_calc.py adds 1, 2 and 3" } });
    assert.equal(done.outcome, "integrated", done.text);
  });

  test("a second package reuses the checks and takes the next number", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    await finish(id);
    const { checks, ...rest } = JOB;
    const second = await open(rest);
    assert.equal(second.id, "T2");
    assert.match(second.text, /python3 test_calc\.py/);
    assert.match(second.text, /T1/);
  });

  test("a refactor may add tests, also when golden runs the whole suite", async () => {
    // Not word for word a check. It prints how many tests it ran, on stdout.
    const refactor = { metric: "lines", measure: "wc -l < calc.py", golden: ["python3 -m unittest discover 2>&1 | grep Ran"] };
    const one = "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 2), 3)\n";
    put("test_add.py", one);
    put("agent_tests/__init__.py", "");
    git("add", "-A");
    git("commit", "-qm", "a suite");
    const { id, folder } = await begin({ refactor, owned_paths: ["calc.py", "agent_tests/"] });
    put("calc.py", "add = lambda a, b: a + b\n", folder);
    put("agent_tests/test_more.py", one, folder);
    const done = await finish(id);
    assert.equal(done.outcome, "integrated", done.text);
  });

  test("there is no worker to pass a message to", async () => {
    const { id } = await begin();
    await assert.rejects(run(id, { message: "go on" }), /doing T1 yourself/);
  });

  test("a call in between changes nothing and says where the work is", async () => {
    const { id, folder } = await begin();
    const again = await run(id);
    assert.equal(again.outcome, "own_work");
    assert.ok(again.text.includes(folder));
  });

  test("a conflict with main is brought into the folder to resolve", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    put("calc.py", "def add(a, b):\n    return b + a\n");
    git("commit", "-qam", "meanwhile");
    const clash = await finish(id);
    assert.equal(clash.outcome, "merge_failed");
    assert.match(clash.text, /calc\.py/);
    assert.match(readFileSync(join(folder, "calc.py"), "utf8"), /<<<<<<</);
    assert.match((await finish(id)).text, /conflict marker/);
    put("calc.py", GOOD, folder);
    const done = await finish(id);
    assert.equal(done.outcome, "integrated", done.text);
    assert.equal(readFileSync(join(repo, "calc.py"), "utf8"), GOOD);
  });
});

describe("planted faults are refused", () => {
  const faults = {
    "a file outside the promise": [(f) => put("other.py", "x = 1\n", f), /outside contract: other\.py/],
    "a weakened test": [(f) => put("test_calc.py", "from calc import add\n", f), /assertions removed/],
    "a skipped test": [(f) => put("test_calc.py", ["import pytest", "@pytest.mark.skip", "def test_x(): pass", TEST].join("\n"), f), /skip marker/],
    "a secret": [(f) => put("calc.py", `${GOOD}KEY = "AKIA${"A".repeat(16)}"\n`, f), /possible secret at calc\.py/],
    "a failing check": [(f) => put("calc.py", "def add(a, b, c=0):\n    return 0\n", f), /python3 test_calc\.py. exits 1/],
  };
  for (const [name, [plant, words]] of Object.entries(faults)) {
    test(name, async () => {
      const { id, folder } = await begin();
      put("calc.py", GOOD, folder);
      plant(folder);
      await refused(id, await finish(id), words);
      // Put right, the same package goes through, and the fault is in no commit that reaches main.
      put("calc.py", GOOD, folder);
      put("test_calc.py", TEST, folder);
      rmSync(join(folder, "other.py"), { force: true });
      const done = await finish(id);
      assert.equal(done.outcome, "integrated", done.text);
      assert.ok(!git("log", "-p", "main").includes("AKIA"));
    });
  }

  for (const [name, owned, path] of [["taken from", "moved.txt", "notes.txt"], ["put in", "notes.txt", "moved.txt"]]) {
    test(`a file ${name} a place outside the promise by moving it`, async () => {
      put("notes.txt", "one\ntwo\nthree\n");
      git("add", "-A");
      git("commit", "-qm", "notes");
      const { id, folder } = await begin({ owned_paths: ["calc.py", owned] });
      renameSync(join(folder, "notes.txt"), join(folder, "moved.txt"));
      const result = await finish(id);
      assert.equal(result.outcome, "handoff_failed");
      assert.match(result.text, new RegExp(`outside contract: ${path}`));
      assert.ok(existsSync(join(repo, "notes.txt")));
      assert.ok(!states(id).includes("INTEGRATED"));
    });
  }

  test("a claim without an answer", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    await refused(id, await finish(id, { shown: {} }), /C1/);
    await refused(id, await finish(id, { shown: { C1: " " } }), /C1/);
    await refused(id, await finish(id, { shown: { ...SHOWN, C9: "x" } }), /C9/);
  });

  test("a merge without the human's words", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    const result = await finish(id, { mergeApproval: "  " });
    assert.equal(result.outcome, "needs_approval");
    assert.equal(git("rev-list", "--count", "main"), "1");
  });

  test("a refactor that changes behaviour", async () => {
    const refactor = { metric: "lines", measure: "wc -l < calc.py", golden: ["python3 -c 'from calc import add; print(add(1, 2))'"] };
    const { id, folder } = await begin({ refactor, checks: ["true"] });
    put("calc.py", "add = lambda a, b: a - b\n", folder);
    await refused(id, await finish(id), /output or exit code differs/);
  });

  test("a bug fix whose test already passes on the old code", async () => {
    const { id, folder } = await begin({ contract: [{ claim: "c", evidence: "e", regression_test: "python3 test_calc.py" }] });
    put("calc.py", GOOD, folder);
    await refused(id, await finish(id), /passes on base, should fail/);
  });

  test("nothing changed", async () => {
    const { id } = await begin();
    await refused(id, await finish(id), /nothing (has )?changed/);
  });

  test("edits made in the main folder", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    put("calc.py", GOOD);
    await refused(id, await finish(id), /main tree is not clean/);
  });

  test("own work the task is not shown to be simple enough for", async () => {
    const { id } = await open({ ...JOB, risk_answers: { ...NO, exact_result: { answer: "no" } } });
    const result = await run(id, { self: true });
    assert.equal(result.outcome, "blocked");
    assert.match(result.text, /medium-risk/);
  });
  test("own work above low risk", async () => {
    const { id } = await open({ ...JOB, risk_answers: { ...NO, clock: { answer: "yes", quote: "today" } } });
    const result = await run(id, { self: true });
    assert.equal(result.outcome, "blocked");
    assert.match(result.text, /medium-risk/);
    assert.deepEqual(ownFolders(repo), []);
  });
});

describe("opening", () => {
  const nothingWritten = () => assert.ok(!existsSync(join(repo, ".planning/ledger/T1.package.yaml")));

  test("a comparison command that cannot work on the old code is refused before any work", async () => {
    const refactor = { metric: "lines", measure: "wc -l < calc.py", golden: ["python3 -c 'from calc import add; print(add(1, 2, c=3))'"] };
    await assert.rejects(open({ ...JOB, refactor }), /unexpected keyword argument 'c'/);
    nothingWritten();
  });
  test("a check that cannot run is refused; one that fails today is only told", async () => {
    await assert.rejects(open({ ...JOB, checks: ["no-such-program"] }), /no-such-program/);
    nothingWritten();
    assert.match((await open({ ...JOB, checks: ["false"] })).text, /fails on main today: false/);
  });
  test("every problem of a bad request is named at once", async () => {
    await assert.rejects(open({ objective: "x", risk_answers: NO }), (e) => /owned_paths/.test(e.message) && /specs/.test(e.message));
    nothingWritten();
  });
  test("a task counts as simple only on words the human wrote or a cited spec holds", async () => {
    const quoting = (quote) => ({ ...JOB, risk_answers: { ...NO, one_place: { answer: "yes", quote } } });
    await assert.rejects(open(quoting("only one function changes")), /the quote for one_place is not in the human's messages or a cited spec/);
    await assert.rejects(open(quoting("dd handle")), /not in the human's messages/, "part of a word is not a quote");
    await assert.rejects(open(quoting("...")), /not in the human's messages/);
    nothingWritten();
    put(".planning/specs/s.md", "# Sums\n\nOnly one function changes.\n");
    const { specs_none, ...job } = quoting("only one function changes");
    assert.match((await open({ ...job, specs: [".planning/specs/s.md#Sums"] })).text, /low-risk \(risk tier LOW\)/);
  });
  test("a detached main folder has no branch to merge into", async () => {
    git("checkout", "-q", "--detach");
    await assert.rejects(open(JOB), /branch/);
    nothingWritten();
  });
  test("a given id is kept, and never used twice", async () => {
    assert.equal((await open({ ...JOB, id: "T300" })).id, "T300");
    await assert.rejects(open({ ...JOB, id: "T300" }), /T300/);
    assert.equal((await open(JOB)).id, "T301");
  });
});

describe("replacing a package", () => {
  test("the rest is copied, the work goes along, and the old one is closed", async () => {
    const { id, folder } = await begin({ owned_paths: ["calc.py"] });
    put("calc.py", GOOD, folder);
    put("test_calc.py", `${TEST}assert add(1, 2, 3) == 6\n`, folder);
    const before = readFileSync(join(repo, `.planning/ledger/${id}.package.yaml`), "utf8");
    await refused(id, await finish(id), /outside contract: test_calc\.py/);
    const next = await open({ replaces: id, owned_paths: JOB.owned_paths });
    assert.equal(next.id, "T2");
    assert.equal(readFileSync(join(repo, `.planning/ledger/${id}.package.yaml`), "utf8"), before);
    assert.match(ledger("T2"), /replaces: T1\nchanged: owned_paths/);
    assert.deepEqual(ownFolders(repo), [], "the old folder is closed");
    const old = await finish(id);
    assert.equal(old.outcome, "blocked");
    assert.match(old.text, /T2/);
    await run("T2", { self: true });
    assert.equal(readFileSync(join(ownFolders(repo)[0], "calc.py"), "utf8"), GOOD);
    const done = await finish("T2");
    assert.equal(done.outcome, "integrated", done.text);
  });
  test("a path that asked for a reviewer asks for one from the start in the replacement", async () => {
    const checks = join(repo, ".planning/orch/roles/checks.yaml");
    const { id, folder } = await begin();
    writeFileSync(checks, `${readFileSync(checks, "utf8")}\n  - use: touches\n    paths: [calc.py]\n    then: raise medium-risk\n`);
    put("calc.py", GOOD, folder);
    const reviewer = [];
    const raised = await runPackage({ cwd: repo, id, shown: SHOWN }, { ...deps(id), start: async (a) => (reviewer.push(a.work), "dispatched") });
    assert.equal(raised.outcome, "started", raised.text);
    assert.deepEqual(reviewer, ["review"]);
    const lanes = join(repo, ".planning/ledger/T1.lanes.json");
    const { review, ...rest } = JSON.parse(readFileSync(lanes, "utf8"));
    writeFileSync(lanes, JSON.stringify(rest));
    const next = await open({ replaces: id, objective: "the same, smaller" });
    const again = await run(next.id, { self: true });
    assert.equal(again.outcome, "blocked");
    assert.match(again.text, /medium-risk route \(raised from low-risk by may touch: calc\.py\)/);
  });

  test("a plan is corrected while its goldfish is still open, and the corrected plan is not read again", async () => {
    const { id } = await open({ ...JOB, risk_answers: { ...NO, cannot_undo: { answer: "yes", quote: "three numbers" } } });
    const started = [];
    const go = (pkg) => runPackage({ cwd: repo, id: pkg }, { ...deps(pkg), see: async (w) => ({ ...(await deps(pkg).see(w)), agent: "idle" }), start: async (a) => (started.push(a), "dispatched") });
    await go(id);
    const findings = [{ plan: "missing", case: "add(1)", leads_to: "a TypeError", quote: "three numbers" }];
    mkdirSync(dirname(started[0].report), { recursive: true });
    await new Promise((later) => setTimeout(later, 20)); // a result counts only when it is newer than the start
    writeFileSync(`${absolute(started[0].report)}.result.json`, JSON.stringify({ kind: "goldfish", outcome: "done", findings }));
    assert.match((await go(id)).text, /add\(1\)[^]*replaces T1/);
    const idle = { caller: ORCHESTRATOR, run: async (json) => helper("open_package.py", json), see: async () => ({ agent: "idle", result: null }) };
    const next = await openPackage({ cwd: repo, reportDir: join(dirname(repo), "reports"), words: WORDS, replaces: id, shape: "refuse fewer than two numbers" }, idle);
    await go(next.id);
    assert.deepEqual(started.map((a) => a.agent), ["t1_goldfish", "t2_executor"]);
  });

  test("edits not yet handed in go along too", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    await open({ replaces: id, risk_answers: NO });
    await run("T2", { self: true });
    assert.equal(readFileSync(join(ownFolders(repo)[0], "calc.py"), "utf8"), GOOD);
  });
  test("a merged or already replaced package cannot be replaced", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    await finish(id);
    await assert.rejects(open({ replaces: id, risk_answers: NO }), /merged/);
    await open(JOB);
    await open({ replaces: "T2", objective: "y" });
    await assert.rejects(open({ replaces: "T2", objective: "z" }), /T3/);
  });
});

describe("changing who does the work", () => {
  test("own work whose route is raised by a check gets the reviewer of that route", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    const d = deps(id);
    const raised = async (step, args) => {
      const res = await d.run(step, args);
      return step === "status" ? { ...res, stdout: JSON.stringify({ ...JSON.parse(res.stdout), route: "medium-risk" }) } : res;
    };
    const started = [];
    const result = await runPackage({ cwd: repo, id, shown: SHOWN, mergeApproval: APPROVAL }, { ...d, run: raised, start: async (a) => (started.push(a.work), "dispatched") });
    assert.equal(result.outcome, "started", result.text);
    assert.deepEqual(started, ["review"]);
    const told = [];
    const asking = { ...d, run: raised, see: async (w) => (w.own ? d.see(w) : { agent: "idle", result: { outcome: "question", reason: "which file?" } }), tell: async (w, m) => told.push([w.agent, m]) };
    assert.equal((await runPackage({ cwd: repo, id, message: "calc.py" }, asking)).outcome, "waiting");
    assert.deepEqual(told, [["t1_review", "calc.py"]]);
    assert.equal(git("rev-list", "--count", "main"), "1");
  });

  test("approval given with a hand-in that fails is kept", async () => {
    const { id, folder } = await begin();
    put("calc.py", GOOD, folder);
    await finish(id, { shown: {} });
    assert.equal((await run(id, { shown: SHOWN })).outcome, "integrated");
  });

  test("own work can be handed to a worker, who gets the same folder", async () => {
    const { id, folder } = await begin();
    const d = deps(id);
    const started = [];
    const result = await runPackage({ cwd: repo, id, self: false }, { ...d, start: async (a) => (started.push(a.agent), "dispatched") });
    assert.equal(result.outcome, "started");
    assert.deepEqual(started, ["t1_executor2"]);
    assert.deepEqual(ownFolders(repo), []);
    assert.equal(readDispatches(repo, id).implementation.own, undefined);
    assert.ok(existsSync(folder));
  });
});
