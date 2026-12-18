// Behaviour tests for the A/B comparison: the table and delta lines, and the CLI's exit codes.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { table, type Row } from "./compare.ts";

const cliPath = join(import.meta.dirname, "compare.ts");
const fixture = (name: string) => join(import.meta.dirname, "fixtures", name);

const zero = { pass: 0, fail: 0, "not-run": 0, "not-graded": 0 };
const counts = (c: Partial<typeof zero>): Row["counts"] => ({ ...zero, ...c });

function withTmp(body: (root: string) => void): void {
  const root = mkdtempSync(join(tmpdir(), "compare-"));
  try {
    body(root);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

// A Harbor-like job directory with one trial per fixture name.
function jobDir(root: string, name: string, fixtures: string[]): string {
  const dir = join(root, name);
  mkdirSync(dir, { recursive: true });
  fixtures.forEach((f, i) => cpSync(fixture(f), join(dir, `trial-${i}`), { recursive: true }));
  return dir;
}

function runCli(manifest: string) {
  return spawnSync(process.execPath, [cliPath, manifest], { encoding: "utf8" });
}

test("CLI counts each trial's verdict into its row", () => {
  withTmp((root) => {
    const job = jobDir(root, "job", ["pass-mock", "pass-mock", "fail-wrong-output", "agent-timeout", "verifier-crashed"]);
    const manifest = join(root, "ab.tsv");
    writeFileSync(manifest, `m\tt\tcontrol\t${job}\n\n`);
    const result = runCli(manifest);
    assert.equal(result.status, 0, result.stderr);
    // pass 2, fail 1, not-run 1, not-graded 1: the rate uses pass and fail only
    assert.ok(result.stdout.split("\n").includes("| m | t | control | 2 | 1 | 1 | 1 | 2/3 (67%) |"), result.stdout);
  });
});

test("pass rate counts only pass and fail; n/a when nothing is graded", () => {
  const out = table([
    { model: "m", task: "a", arm: "control", counts: counts({ pass: 3, fail: 2, "not-run": 4, "not-graded": 1 }) },
    { model: "m", task: "b", arm: "control", counts: counts({ "not-run": 2 }) },
  ]).split("\n");
  assert.ok(out.includes("| m | a | control | 3 | 2 | 4 | 1 | 3/5 (60%) |"));
  assert.ok(out.includes("| m | b | control | 0 | 0 | 2 | 0 | n/a |"));
});

test("total rows sum the tasks per arm and sit after the task rows; delta uses the totals", () => {
  const out = table([
    { model: "m", task: "t1", arm: "control", counts: counts({ pass: 1, fail: 1 }) },
    { model: "m", task: "t2", arm: "control", counts: counts({ fail: 2 }) },
    { model: "m", task: "t1", arm: "skill", counts: counts({ pass: 2 }) },
    { model: "m", task: "t2", arm: "skill", counts: counts({ pass: 1, fail: 1, "not-run": 3 }) },
  ]).split("\n");
  assert.ok(out.includes("| m | all | control | 1 | 3 | 0 | 0 | 1/4 (25%) |"));
  assert.ok(out.includes("| m | all | skill | 3 | 1 | 3 | 0 | 3/4 (75%) |"));
  assert.ok(out.includes("m: skill minus control pass rate = +50 pts (skill 3/4, control 1/4)"));
  const allControl = out.findIndex((l) => l.startsWith("| m | all | control"));
  const lastTask = out.findIndex((l) => l.startsWith("| m | t2 | skill"));
  assert.ok(allControl > lastTask);
});

test("sort order: model, then task, then control before skill, totals last per model", () => {
  const cell = (model: string, task: string, arm: Row["arm"]): Row => ({ model, task, arm, counts: counts({}) });
  const out = table([cell("b", "t1", "skill"), cell("a", "t2", "control"), cell("a", "t1", "skill"), cell("a", "t1", "control")]);
  const keys = out
    .split("\n")
    .filter((l) => l.startsWith("| ") && !l.includes("model") && !l.startsWith("| ---"))
    .map((l) => l.split("|").slice(1, 4).map((c) => c.trim()).join("/"));
  assert.deepEqual(keys, [
    "a/t1/control",
    "a/t1/skill",
    "a/t2/control",
    "a/all/control",
    "a/all/skill",
    "b/t1/skill",
    "b/all/control",
    "b/all/skill",
  ]);
});

test("delta is negative when skill is worse, and n/a when a side has no graded trials", () => {
  const worse = table([
    { model: "m", task: "t", arm: "control", counts: counts({ pass: 3, fail: 1 }) },
    { model: "m", task: "t", arm: "skill", counts: counts({ pass: 1, fail: 3 }) },
  ]);
  assert.ok(worse.includes("m: skill minus control pass rate = -50 pts (skill 1/4, control 3/4)"));
  const noSkill = table([
    { model: "m", task: "t", arm: "control", counts: counts({ pass: 1, fail: 1 }) },
    { model: "m", task: "t", arm: "skill", counts: counts({ "not-run": 2 }) },
  ]);
  assert.ok(noSkill.includes("m: skill minus control pass rate = n/a (skill 0/0, control 1/2)"));
});

test("bad manifest line exits 64 and names its line", () => {
  withTmp((root) => {
    const job = jobDir(root, "job", ["pass-mock"]);
    const manifest = join(root, "bad.tsv");
    writeFileSync(manifest, `m\tt\tcontrol\t${job}\nm\tt\tcontrol\n`);
    const result = runCli(manifest);
    assert.equal(result.status, 64);
    assert.match(result.stderr, /:2: /);
    writeFileSync(manifest, `m\tt\tbaseline\t${job}\n`);
    assert.equal(runCli(manifest).status, 64);
  });
});

test("missing jobdir exits 1", () => {
  withTmp((root) => {
    const manifest = join(root, "missing.tsv");
    writeFileSync(manifest, `m\tt\tskill\t${join(root, "no-such-job")}\n`);
    const result = runCli(manifest);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /jobdir not found/);
    assert.equal(result.stdout, "");
  });
});
