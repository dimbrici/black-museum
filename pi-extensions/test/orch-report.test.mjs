// Tests for the worker's result: the rules in lib/orch-report.mjs, and the orch-report.ts
// entry loaded the way pi loads it through jiti (skipped with an UNVERIFIED reason when pi
// is absent).

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { afterEach, describe, test } from "node:test";

import {
  KINDS,
  OUTCOMES,
  TOOL_OUTCOMES,
  checkReport,
  judgeStop,
  readResult,
  reportPathFor,
  resultPathFor,
  writeResult,
} from "../lib/orch-report.mjs";
import { jitiStaticPath } from "./jiti-path.mjs";

const tempRoots = [];
const makeTemp = (prefix = "orch-report-") => {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempRoots.push(dir);
  return dir;
};
afterEach(() => {
  while (tempRoots.length) rmSync(tempRoots.pop(), { recursive: true, force: true });
});

const facts = (over = {}) => ({ reportExists: true, ...over });

describe("resultPathFor and reportPathFor", () => {
  test("sits beside the report and round-trips", () => {
    assert.equal(resultPathFor("/r/T1.report.md"), "/r/T1.report.md.result.json");
    assert.equal(reportPathFor("/r/T1.report.md.result.json"), "/r/T1.report.md");
    assert.equal(reportPathFor("/r/other.json"), "");
  });
});

describe("OUTCOMES", () => {
  test("names the outcomes each kind may report", () => {
    assert.deepEqual(KINDS, ["implementation", "review", "goldfish", "other"]);
    assert.deepEqual(OUTCOMES.implementation, ["ready", "blocked", "brief_rejected", "question"]);
    assert.deepEqual(OUTCOMES.review, ["pass", "fail", "insufficient", "question"]);
    assert.deepEqual(OUTCOMES.other, ["done", "blocked", "question"]);
  });
  test("finished is not the worker's to claim; every judgment is", () => {
    assert.deepEqual(TOOL_OUTCOMES.implementation, ["blocked", "brief_rejected", "question"]);
    assert.deepEqual(TOOL_OUTCOMES.other, ["blocked", "question"]);
    assert.deepEqual(TOOL_OUTCOMES.review, OUTCOMES.review);
    assert.deepEqual(TOOL_OUTCOMES.goldfish, ["done"], "the clock gives timeout, and it has no way to say no");
  });
});

describe("checkReport", () => {
  test("accepts a review verdict", () => {
    const r = checkReport("review", { outcome: "pass", summary: "done" }, facts());
    assert.deepEqual(r, { ok: true, result: { kind: "review", outcome: "pass", head_sha: null, reason: null, summary: "done", by: "orch_report", cases: [] } });
  });

  test("refuses ready: code decides that when the worker stops", () => {
    const r = checkReport("implementation", { outcome: "ready", summary: "" }, facts());
    assert.equal(r.ok, false);
    assert.match(r.problem, /outcome must be one of blocked, brief_rejected, question/);
  });

  test("refuses an outcome another kind owns", () => {
    const r = checkReport("implementation", { outcome: "pass", summary: "" }, facts());
    assert.equal(r.ok, false);
    assert.match(r.problem, /outcome must be one of blocked, brief_rejected/);
  });

  test("refuses when the report file is missing", () => {
    const r = checkReport("review", { outcome: "pass", summary: "" }, facts({ reportExists: false }));
    assert.equal(r.ok, false);
    assert.match(r.problem, /write the report first/);
  });

  test("blocked needs a reason", () => {
    assert.match(checkReport("implementation", { outcome: "blocked", summary: "" }, facts()).problem, /reason/);
    const r = checkReport("implementation", { outcome: "blocked", reason: "no access", summary: "" }, facts());
    assert.equal(r.ok, true);
    assert.equal(r.result.reason, "no access");
    assert.equal(r.result.head_sha, null);
  });

  test("a review passes or fails without a commit", () => {
    const r = checkReport("review", { outcome: "fail", summary: "2 findings" }, facts());
    assert.equal(r.ok, true);
    assert.equal(r.result.outcome, "fail");
  });

  test("insufficient needs a reason", () => {
    assert.match(checkReport("review", { outcome: "insufficient", summary: "" }, facts()).problem, /reason/);
  });

  test("any kind may ask a question, before any report exists", () => {
    assert.match(checkReport("implementation", { outcome: "question", summary: "" }, facts()).problem, /the question, in reason/);
    const r = checkReport("implementation", { outcome: "question", reason: "Which API version?", summary: "" }, facts({ reportExists: false }));
    assert.equal(r.ok, true);
    assert.equal(r.result.reason, "Which API version?");
  });

  test("a goldfish hands in findings and needs no report file", () => {
    const findings = [{ plan: "missing", case: "twice", leads_to: "paid twice", quote: "once" }];
    const r = checkReport("goldfish", { outcome: "done", summary: "", findings }, facts({ reportExists: false }));
    assert.deepEqual(r.result.findings, findings);
    assert.deepEqual(checkReport("goldfish", { outcome: "done", summary: "" }, facts()).result.findings, []);
  });

  test("an unknown kind is refused", () => {
    assert.match(checkReport("planner", { outcome: "done", summary: "" }, facts()).problem, /kind/);
  });
});

describe("judgeStop", () => {
  const done = { report: "r/T1.md", reportExists: true, head: "0123456789abcdef", dirty: [], changed: true, finalText: "All done." };
  const stop = (kind, over = {}, reminded = false) => judgeStop(kind, { ...done, ...over }, reminded);

  test("an implementation that is reported and committed is ready, without any tool call", () => {
    assert.deepEqual(stop("implementation"), {
      result: { kind: "implementation", outcome: "ready", head_sha: "0123456789abcdef", reason: null, summary: "All done.", by: "settle_hook" },
    });
  });

  for (const [name, over, says] of [
    ["no report", { reportExists: false }, /r\/T1\.md is missing or empty/],
    ["uncommitted files", { dirty: ["src/a.py", "src/b.py"] }, /2 uncommitted or untracked file\(s\): src\/a\.py, src\/b\.py/],
    ["git cannot tell", { head: null, dirty: null }, /git/],
    ["nothing happened since the prompt", { changed: false }, /nothing was committed or reported/],
  ]) {
    test(`${name}: the reminder says what is missing, and a second stop is recorded with it`, () => {
      const first = stop("implementation", over);
      assert.match(first.remind, says);
      assert.match(first.remind, /orch_report/);
      const { result } = stop("implementation", over, true);
      assert.equal(result.outcome, "no_report");
      assert.equal(result.head_sha, null);
      assert.match(result.reason, says);
      assert.equal(result.summary, "All done.");
    });
  }

  test("a plan or decision is done once its report is written, whatever the tree looks like", () => {
    const { result } = stop("other", { head: null, dirty: ["someone-elses.py"] });
    assert.equal(result.outcome, "done");
    assert.equal(result.head_sha, null);
    assert.match(stop("other", { reportExists: false }).remind, /r\/T1\.md is missing[^]*blocked, question/);
    assert.match(stop("other", { changed: false }).remind, /since your last prompt/);
  });

  test("a judgment is never guessed: a review without one is not done", () => {
    const first = stop("review");
    for (const outcome of OUTCOMES.review) assert.match(first.remind, new RegExp(outcome));
    assert.equal(stop("review", {}, true).result.outcome, "no_report");
  });
});

describe("writeResult and readResult", () => {
  test("round-trip, stamped with the time, creating missing parent directories", () => {
    const dir = makeTemp();
    const path = join(dir, "nested", "r.md.result.json");
    writeResult(path, { kind: "other", outcome: "done", head_sha: null, reason: null, summary: "", by: "orch_report" }, new Date("2026-12-21T10:00:00Z"));
    const back = readResult(path);
    assert.equal(back.outcome, "done");
    assert.equal(back.at, "2026-12-21T10:00:00.000Z");
    assert.deepEqual(JSON.parse(readFileSync(path, "utf8")), back);
  });

  test("readResult is null when missing, invalid JSON, or invalid kind/outcome", () => {
    const dir = makeTemp();
    assert.equal(readResult(join(dir, "none.json")), null);
    writeFileSync(join(dir, "bad.json"), "{", "utf8");
    assert.equal(readResult(join(dir, "bad.json")), null);
    writeFileSync(join(dir, "spoof.json"), JSON.stringify({ kind: "implementation", outcome: "ready FOO=bar" }), "utf8");
    assert.equal(readResult(join(dir, "spoof.json")), null);
    writeFileSync(join(dir, "wrong-kind.json"), JSON.stringify({ kind: "unknown", outcome: "done" }), "utf8");
    assert.equal(readResult(join(dir, "wrong-kind.json")), null);
    writeFileSync(join(dir, "mismatch.json"), JSON.stringify({ kind: "implementation", outcome: "pass" }), "utf8");
    assert.equal(readResult(join(dir, "mismatch.json")), null);
    writeFileSync(join(dir, "noreport.json"), JSON.stringify({ kind: "review", outcome: "no_report" }), "utf8");
    assert.equal(readResult(join(dir, "noreport.json")).outcome, "no_report");
  });
});

// The entry, loaded through pi's own jiti loader.
describe("orch-report.ts entry", () => {
  const here = dirname(new URL(import.meta.url).pathname);
  const entry = resolve(here, "..", "orch-report.ts");

  async function load() {
    const path = jitiStaticPath();
    if (!existsSync(path)) return null;
    // A bare checkout has no node_modules, so typebox is resolved from the copy pi uses.
    const piNodeModules = resolve(dirname(path), "..", "..");
    const pkgDir = join(piNodeModules, "typebox");
    const pkg = JSON.parse(readFileSync(join(pkgDir, "package.json"), "utf8"));
    const exported = pkg.exports?.["."];
    const target = typeof exported === "string" ? exported : (exported?.import ?? exported?.default ?? pkg.main);
    const { createJiti } = await import(path);
    const jiti = createJiti(import.meta.url, { moduleCache: false, alias: { typebox: join(pkgDir, target) } });
    return jiti.import(entry, { default: true });
  }

  /** `cases` is what review_cases.py answers. */
  function fakePi(flags, cases = { code: 0, stdout: "", stderr: "" }) {
    const tools = [];
    const handlers = {};
    const ran = [];
    return {
      ran,
      tools,
      handlers,
      registerFlag() {},
      exec: async (cmd, args) => (ran.push([cmd, ...args]), cases),
      getFlag: (name) => flags[name] ?? "",
      registerTool: (tool) => tools.push(tool),
      on: (event, fn) => (handlers[event] = fn),
    };
  }

  function repo() {
    const dir = makeTemp("orch-report-repo-");
    const git = (...args) => execFileSync("git", ["-C", dir, ...args], { encoding: "utf8" }).trim();
    git("init", "-q");
    git("config", "user.email", "t@example.com");
    git("config", "user.name", "t");
    writeFileSync(join(dir, "a.txt"), "a", "utf8");
    git("add", ".");
    git("commit", "-qm", "a");
    return { dir, head: git("rev-parse", "HEAD") };
  }

  test("registers nothing for a session without --orch-result", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const pi = fakePi({});
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: tmpdir() });
    assert.equal(pi.tools.length, 0);
    const out = await pi.handlers.agent_before_settle?.({ entries: [] }, { cwd: tmpdir() });
    assert.equal(out, undefined);
  });

  test("a worker's orch_report writes the result and ends the run", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const report = join(dir, "review.md");
    writeFileSync(report, "OK", "utf8");
    const pi = fakePi({ "orch-result": resultPathFor(report), "orch-kind": "review" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    assert.ok(tool, "orch_report registered");
    const out = await tool.execute("id", { outcome: "pass", summary: "ok" }, undefined, undefined, { cwd: dir });
    assert.equal(out.terminate, true);
    assert.equal(readResult(resultPathFor(report)).outcome, "pass");
    assert.equal(await pi.handlers.agent_before_settle({ entries: [] }, { cwd: dir }), undefined);
  });

  test("a verdict its cases do not bear out is refused, and nothing is written", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const report = join(dir, "review.md");
    writeFileSync(report, "OK", "utf8");
    const flags = { "orch-result": resultPathFor(report), "orch-kind": "review", "orch-package": "T1" };
    const pi = fakePi(flags, { code: 1, stdout: "case 1 (C1): `true` exited 1\n", stderr: "" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    const cases = [{ claim: "C1", quote: "a works", run: "true" }];
    const say = (params) => tool.execute("id", { summary: "", ...params }, undefined, undefined, { cwd: dir });
    await assert.rejects(say({ outcome: "pass", cases }), /`true` exited 1/);
    assert.equal(existsSync(resultPathFor(report)), false);
    const [[cmd, script, repo, id, reviewed, result]] = pi.ran;
    assert.deepEqual([cmd, script, repo, id, reviewed], ["python3", join(dir, ".planning/orch/roles/review_cases.py"), dir, "T1", report]);
    assert.deepEqual(JSON.parse(result).cases, cases);

    // Without a verdict there is nothing to bear out.
    await say({ outcome: "insufficient", reason: "no tool" });
    assert.equal(pi.ran.length, 1);
    assert.equal(readResult(resultPathFor(report)).outcome, "insufficient");
  });

  test("an executor that just stops is judged by its work", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const { dir, head } = repo();
    // Files under .planning belong to the Orchestrator and never count as uncommitted work.
    const report = join(dir, ".planning", "T1-report.md");
    mkdirSync(dirname(report), { recursive: true });
    const pi = fakePi({ "orch-result": resultPathFor(report), "orch-kind": "implementation" });
    register(pi);
    const ctx = { cwd: dir };
    const stops = () => pi.handlers.agent_before_settle({ outcome: "completed", entries: [] }, ctx);
    await pi.handlers.session_start?.({}, ctx);
    await pi.handlers.before_agent_start?.({}, ctx);

    writeFileSync(join(dir, "b.txt"), "b", "utf8");
    const first = await stops();
    assert.equal(first.continue, true);
    assert.match(first.entries.at(-1).content, /T1-report\.md is missing[^]*b\.txt/);

    writeFileSync(report, "# report", "utf8");
    execFileSync("git", ["-C", dir, "add", "b.txt"]);
    execFileSync("git", ["-C", dir, "commit", "-qm", "b"]);
    assert.equal(await stops(), undefined);
    const saved = readResult(resultPathFor(report));
    assert.equal(saved.outcome, "ready");
    assert.notEqual(saved.head_sha, head);

    // Prompted again, it does nothing: the old commit and report do not count a second time.
    await pi.handlers.before_agent_start?.({}, ctx);
    assert.match((await stops()).entries.at(-1).content, /nothing was committed or reported/);
  });

  test("a worker whose own command still runs is not finished; it hands in after the knock", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const { dir } = repo();
    const report = join(dir, ".planning", "T1-report.md");
    mkdirSync(dirname(report), { recursive: true });
    const session = join(dir, ".planning", "session.jsonl");
    const runs = join(makeTemp("orch-report-runs-"), "runs");
    const run = join(runs, "t1_executor", "r1");
    mkdirSync(run, { recursive: true });
    writeFileSync(join(run, "owner.json"), JSON.stringify({ name: "t1_executor", pane_id: "p1", session_file: session }));
    writeFileSync(join(run, "pid"), `${process.pid}\n`);
    writeFileSync(join(run, "relay_pid"), `${process.pid}\n`);
    writeFileSync(join(run, "log"), "");
    process.env.RUN_COMMAND_RUNS_DIR = runs;
    t.after(() => delete process.env.RUN_COMMAND_RUNS_DIR);

    const result = resultPathFor(report);
    const pi = fakePi({ "orch-result": result, "orch-kind": "implementation" });
    register(pi);
    const ctx = { cwd: dir, sessionManager: { getSessionFile: () => session } };
    const stops = () => pi.handlers.agent_before_settle({ outcome: "completed", entries: [] }, ctx);
    await pi.handlers.session_start?.({}, ctx);
    await pi.handlers.before_agent_start?.({ messageType: "user", prompt: "do T1" }, ctx);
    execFileSync("git", ["-C", dir, "commit", "-q", "--allow-empty", "-m", "work"]);
    writeFileSync(report, "# report", "utf8");
    assert.equal(await stops(), undefined, "it is not told to go on: it waits for its command");
    assert.equal(existsSync(result), false, "nothing is handed in while the tests run");
    writeFileSync(join(run, "relay_pid"), "2147483647\n");
    assert.equal(await stops(), undefined);
    assert.equal(existsSync(result), false, "nor when the watcher is gone");

    // The command ends and its relay knocks. Nothing changes in the tree after that.
    writeFileSync(join(run, "exit"), "0\n");
    writeFileSync(join(run, "knocks.jsonl"), `${JSON.stringify({ key: "DONE", at: Date.now() / 1000, window: 0 })}\n`);
    await pi.handlers.before_agent_start?.({ messageType: "user", prompt: "RUN_EVENT: RUN=r1 STATE=DONE EXIT=0" }, ctx);
    assert.equal(await stops(), undefined);
    assert.equal(readResult(result).outcome, "ready", "the work done before the knock still counts");
  });

  test("a review verdict is refused while the reviewer's own command runs; a question is not", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const session = join(dir, "session.jsonl");
    const run = join(dir, "runs", "t1_reviewer", "r1");
    mkdirSync(run, { recursive: true });
    writeFileSync(join(run, "owner.json"), JSON.stringify({ session_file: session }));
    writeFileSync(join(run, "pid"), `${process.pid}\n`);
    process.env.RUN_COMMAND_RUNS_DIR = join(dir, "runs");
    t.after(() => delete process.env.RUN_COMMAND_RUNS_DIR);

    const result = join(dir, "r.md.result.json");
    writeFileSync(join(dir, "r.md"), "# review", "utf8");
    const ctx = { cwd: dir, sessionManager: { getSessionFile: () => session } };
    const pi = fakePi({ "orch-result": result, "orch-kind": "review" });
    register(pi);
    await pi.handlers.session_start?.({}, ctx);
    const tool = pi.tools.find((x) => x.name === "orch_report");
    const call = (params) => tool.execute("id", { summary: "", ...params }, undefined, undefined, ctx);
    await assert.rejects(call({ outcome: "pass" }), /your own command still runs/);
    assert.equal(existsSync(result), false);
    await call({ outcome: "question", reason: "Which schema?" });
    assert.equal(readResult(result).outcome, "question");
    rmSync(result);
  });

  test("a goldfish is asked to finish after three minutes and stopped after four", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    t.mock.timers.enable({ apis: ["setTimeout"] });
    const start = async () => {
      const result = join(makeTemp(), "g.md.result.json");
      const pi = fakePi({ "orch-result": result, "orch-kind": "goldfish" });
      const seen = { asked: [], stopped: 0 };
      pi.sendUserMessage = (text, options) => seen.asked.push([text, options]);
      register(pi);
      const ctx = { cwd: dirname(result), abort: () => (seen.stopped += 1) };
      await pi.handlers.session_start({}, ctx);
      await pi.handlers.before_agent_start({ prompt: "the brief" }, ctx);
      return { result, seen, ctx, tool: pi.tools[0], pi };
    };
    const slow = await start();
    t.mock.timers.tick(3 * 60_000);
    assert.match(slow.seen.asked[0][0], /time is up[^]*orch_report/i);
    assert.deepEqual(slow.seen.asked[0][1], { deliverAs: "steer" });
    await slow.pi.handlers.before_agent_start({ prompt: slow.seen.asked[0][0] }, slow.ctx);
    t.mock.timers.tick(60_000);
    assert.equal(slow.seen.stopped, 1);
    assert.equal(readResult(slow.result).outcome, "timeout");

    const quick = await start();
    await quick.tool.execute("id", { outcome: "done", summary: "" }, undefined, undefined, quick.ctx);
    t.mock.timers.tick(5 * 60_000);
    assert.deepEqual(quick.seen, { asked: [], stopped: 0 });
    assert.equal(readResult(quick.result).outcome, "done");
  });

  test("a knock does not answer the question a worker asked", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const result = join(dir, "r.md.result.json");
    const pi = fakePi({ "orch-result": result, "orch-kind": "implementation" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    await tool.execute("id", { outcome: "question", reason: "Which schema?", summary: "" }, undefined, undefined, { cwd: dir });
    await pi.handlers.before_agent_start?.({ messageType: "user", prompt: "RUN_EVENT: RUN=r1 STATE=DONE EXIT=0" }, { cwd: dir });
    assert.equal(readResult(result).outcome, "question");
  });

  test("a refused call throws, so the worker sees the problem", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const pi = fakePi({ "orch-result": join(dir, "missing.md.result.json"), "orch-kind": "review" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    await assert.rejects(tool.execute("id", { outcome: "pass", summary: "" }, undefined, undefined, { cwd: dir }), /write the report first/);
    assert.equal(existsSync(join(dir, "missing.md.result.json")), false);
    // A whitespace-only report is also refused.
    writeFileSync(join(dir, "missing.md"), "   \n", "utf8");
    await assert.rejects(tool.execute("id", { outcome: "pass", summary: "" }, undefined, undefined, { cwd: dir }), /write the report first/);
  });

  test("question works before the report directory exists, and before_agent_start clears open results", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const result = join(dir, "future", "r.md.result.json");
    const pi = fakePi({ "orch-result": result, "orch-kind": "implementation" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    await tool.execute("id", { outcome: "question", reason: "Which schema?", summary: "" }, undefined, undefined, { cwd: dir });
    assert.equal(readResult(result).outcome, "question");
    await pi.handlers.before_agent_start?.({}, { cwd: dir });
    assert.equal(existsSync(result), false, "open question result cleared on next before_agent_start");
  });

  test("stopping without orch_report nudges once (even if agent_start fires on continue), then writes no_report from contextMessages", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const result = join(dir, "r.md.result.json");
    const pi = fakePi({ "orch-result": result, "orch-kind": "review" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    await pi.handlers.before_agent_start?.({}, { cwd: dir });
    const event = {
      outcome: "completed",
      entries: [],
      context: { contextMessages: [{ role: "assistant", content: [{ type: "text", text: "looks good to me" }] }] },
    };
    const first = await pi.handlers.agent_before_settle(event, { cwd: dir });
    assert.equal(first.continue, true);
    assert.equal(first.entries.at(-1).type, "custom_message");
    assert.match(first.entries.at(-1).content, /orch_report/);
    // Pi fires agent_start again when continuing after continue: true; it must not reset nudged.
    await pi.handlers.agent_start?.({}, { cwd: dir });
    const second = await pi.handlers.agent_before_settle(event, { cwd: dir });
    assert.equal(second, undefined);
    const saved = readResult(result);
    assert.equal(saved.outcome, "no_report");
    assert.equal(saved.summary, "looks good to me");
  });

  test("a review worker's session adds --ignore=review_cases to PYTEST_ADDOPTS; other kinds and other sessions do not", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const report = join(dir, "review.md");
    writeFileSync(report, "OK", "utf8");
    const resultPath = resultPathFor(report);
    const saved = process.env.PYTEST_ADDOPTS;
    t.after(() => {
      if (saved === undefined) delete process.env.PYTEST_ADDOPTS;
      else process.env.PYTEST_ADDOPTS = saved;
    });
    const start = async (flags) => {
      const pi = fakePi(flags);
      register(pi);
      await pi.handlers.session_start?.({}, { cwd: dir });
    };

    process.env.PYTEST_ADDOPTS = "-q -p no:cacheprovider";
    await start({ "orch-result": resultPath, "orch-kind": "review" });
    assert.equal(process.env.PYTEST_ADDOPTS, "-q -p no:cacheprovider --ignore=review_cases");

    delete process.env.PYTEST_ADDOPTS;
    await start({ "orch-result": resultPath, "orch-kind": "review" });
    assert.equal(process.env.PYTEST_ADDOPTS, "--ignore=review_cases");

    for (const flags of [
      { "orch-result": resultPath, "orch-kind": "implementation" },
      { "orch-result": resultPath },
      { "orch-kind": "review" },
      {},
    ]) {
      process.env.PYTEST_ADDOPTS = "-q";
      await start(flags);
      assert.equal(process.env.PYTEST_ADDOPTS, "-q", JSON.stringify(flags));
    }
  });

  test("agent_before_settle does not nudge on error or aborted outcomes", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const dir = makeTemp();
    const result = join(dir, "r.md.result.json");
    const pi = fakePi({ "orch-result": result, "orch-kind": "review" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    await pi.handlers.before_agent_start?.({}, { cwd: dir });
    for (const outcome of ["error", "aborted"]) {
      assert.equal(await pi.handlers.agent_before_settle({ outcome, entries: [] }, { cwd: dir }), undefined);
    }
    assert.equal(existsSync(result), false);
  });
});
