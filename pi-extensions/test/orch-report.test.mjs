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
  NUDGE,
  OUTCOMES,
  checkReport,
  noReportResult,
  readResult,
  reportPathFor,
  resultPathFor,
  settleStep,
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

const facts = (over = {}) => ({ reportExists: true, head: "0123456789abcdef", clean: true, ...over });

describe("resultPathFor and reportPathFor", () => {
  test("sits beside the report and round-trips", () => {
    assert.equal(resultPathFor("/r/T1.report.md"), "/r/T1.report.md.result.json");
    assert.equal(reportPathFor("/r/T1.report.md.result.json"), "/r/T1.report.md");
    assert.equal(reportPathFor("/r/other.json"), "");
  });
});

describe("OUTCOMES", () => {
  test("names the outcomes each kind may report", () => {
    assert.deepEqual(KINDS, ["implementation", "review", "readback", "other"]);
    assert.deepEqual(OUTCOMES.implementation, ["ready", "blocked", "brief_rejected", "question"]);
    assert.deepEqual(OUTCOMES.review, ["pass", "fail", "insufficient", "question"]);
    assert.deepEqual(OUTCOMES.readback, ["match", "mismatch", "insufficient", "question"]);
    assert.deepEqual(OUTCOMES.other, ["done", "blocked", "question"]);
  });
});

describe("checkReport", () => {
  test("accepts a ready implementation at the clean branch head", () => {
    const r = checkReport("implementation", { outcome: "ready", head_sha: "0123456", summary: "done" }, facts());
    assert.equal(r.ok, true);
    assert.deepEqual(r.result, { kind: "implementation", outcome: "ready", head_sha: "0123456789abcdef", reason: null, summary: "done", by: "orch_report" });
  });

  test("refuses an outcome another kind owns", () => {
    const r = checkReport("implementation", { outcome: "pass", summary: "" }, facts());
    assert.equal(r.ok, false);
    assert.match(r.problem, /outcome must be one of ready, blocked, brief_rejected/);
  });

  test("refuses when the report file is missing", () => {
    const r = checkReport("review", { outcome: "pass", summary: "" }, facts({ reportExists: false }));
    assert.equal(r.ok, false);
    assert.match(r.problem, /write the report first/);
  });

  test("a ready implementation needs head_sha", () => {
    const r = checkReport("implementation", { outcome: "ready", summary: "" }, facts());
    assert.equal(r.ok, false);
    assert.match(r.problem, /head_sha/);
  });

  test("a ready implementation's head_sha is the branch head", () => {
    const r = checkReport("implementation", { outcome: "ready", head_sha: "fedcba9", summary: "" }, facts());
    assert.equal(r.ok, false);
    assert.match(r.problem, /is not HEAD \(0123456\)/);
  });

  test("a short head_sha is refused", () => {
    const r = checkReport("implementation", { outcome: "ready", head_sha: "012345", summary: "" }, facts());
    assert.equal(r.ok, false);
    assert.match(r.problem, /at least 7/);
  });

  test("a ready implementation needs a clean worktree", () => {
    const r = checkReport("implementation", { outcome: "ready", head_sha: "0123456", summary: "" }, facts({ clean: false }));
    assert.equal(r.ok, false);
    assert.match(r.problem, /uncommitted/);
  });

  test("blocked needs a reason, and skips the commit checks", () => {
    assert.match(checkReport("implementation", { outcome: "blocked", summary: "" }, facts()).problem, /reason/);
    const r = checkReport("implementation", { outcome: "blocked", reason: "no access", summary: "" }, facts({ clean: false, head: null }));
    assert.equal(r.ok, true);
    assert.equal(r.result.reason, "no access");
    assert.equal(r.result.head_sha, null);
  });

  test("a review passes or fails without a commit", () => {
    const r = checkReport("review", { outcome: "fail", summary: "2 findings" }, facts({ head: null, clean: false }));
    assert.equal(r.ok, true);
    assert.equal(r.result.outcome, "fail");
  });

  test("insufficient needs a reason", () => {
    assert.match(checkReport("readback", { outcome: "insufficient", summary: "" }, facts()).problem, /reason/);
  });

  test("any kind may ask a question, before any report exists", () => {
    assert.match(checkReport("implementation", { outcome: "question", summary: "" }, facts()).problem, /the question, in reason/);
    const r = checkReport("implementation", { outcome: "question", reason: "Which API version?", summary: "" }, facts({ reportExists: false, clean: false }));
    assert.equal(r.ok, true);
    assert.equal(r.result.reason, "Which API version?");
  });

  test("an unknown kind is refused", () => {
    assert.match(checkReport("planner", { outcome: "done", summary: "" }, facts()).problem, /kind/);
  });
});

describe("settleStep", () => {
  test("nothing to do once the result is written", () => {
    assert.equal(settleStep({ reported: true, nudged: false }), "none");
  });
  test("nudges once", () => {
    assert.equal(settleStep({ reported: false, nudged: false }), "nudge");
  });
  test("then records that no result came", () => {
    assert.equal(settleStep({ reported: false, nudged: true }), "no_report");
  });
  test("the nudge names the tool", () => {
    assert.match(NUDGE, /orch_report/);
  });
});

describe("noReportResult", () => {
  test("carries the kind and the final words", () => {
    const r = noReportResult("review", "I think it is fine");
    assert.deepEqual(r, { kind: "review", outcome: "no_report", head_sha: null, reason: "the worker stopped without calling orch_report", summary: "I think it is fine", by: "settle_hook" });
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

  function fakePi(flags) {
    const tools = [];
    const handlers = {};
    return {
      tools,
      handlers,
      registerFlag() {},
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
    const { dir, head } = repo();
    const outDir = makeTemp("orch-report-out-");
    const report = join(outDir, "report.md");
    writeFileSync(report, "# report", "utf8");
    // The report lives outside the repo, so the worktree stays clean.
    const pi = fakePi({ "orch-result": resultPathFor(report), "orch-kind": "implementation" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    assert.ok(tool, "orch_report registered");
    const out = await tool.execute("id", { outcome: "ready", head_sha: head.slice(0, 7), summary: "ok" }, undefined, undefined, { cwd: dir });
    assert.equal(out.terminate, true);
    assert.equal(readResult(resultPathFor(report)).head_sha, head);
    assert.equal(await pi.handlers.agent_before_settle({ entries: [] }, { cwd: dir }), undefined);
  });

  test("uncommitted .planning files and Python cache folders do not block a ready implementation", async (t) => {
    const register = await load();
    if (!register) return t.skip("UNVERIFIED: pi's jiti loader not found; set JITI_STATIC");
    const { dir, head } = repo();
    mkdirSync(join(dir, ".planning", "ledger"), { recursive: true });
    writeFileSync(join(dir, ".planning", "ledger", "T1.md"), "# ledger\n", "utf8");
    mkdirSync(join(dir, "tests", "__pycache__"), { recursive: true });
    writeFileSync(join(dir, "tests", "__pycache__", "a.pyc"), "x", "utf8");
    const report = join(dir, ".planning", "T1-report.md");
    writeFileSync(report, "# report", "utf8");
    const pi = fakePi({ "orch-result": resultPathFor(report), "orch-kind": "implementation" });
    register(pi);
    await pi.handlers.session_start?.({}, { cwd: dir });
    const tool = pi.tools.find((x) => x.name === "orch_report");
    const out = await tool.execute("id", { outcome: "ready", head_sha: head.slice(0, 7), summary: "ok" }, undefined, undefined, { cwd: dir });
    assert.equal(out.terminate, true);
    assert.equal(readResult(resultPathFor(report)).outcome, "ready");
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
    assert.equal(first.entries.at(-1).content, NUDGE);
    // Pi fires agent_start again when continuing after continue: true; it must not reset nudged.
    await pi.handlers.agent_start?.({}, { cwd: dir });
    const second = await pi.handlers.agent_before_settle(event, { cwd: dir });
    assert.equal(second, undefined);
    const saved = readResult(result);
    assert.equal(saved.outcome, "no_report");
    assert.equal(saved.summary, "looks good to me");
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
