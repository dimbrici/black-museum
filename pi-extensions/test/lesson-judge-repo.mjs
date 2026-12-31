// A real repository with a merged package whose review failed, and a fake judge.

import { execFileSync, spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { collect } from "../lib/lesson-judge.ts";

const HELPERS = fileURLToPath(new URL("../../framework/helpers", import.meta.url));
export const skip = spawnSync("python3", ["-c", "import yaml"]).status !== 0 ? "UNVERIFIED: needs python3 with PyYAML" : false;

const JUDGE = "judge:\n  provider: fake\n  model: judge-1\n  thinking: high\n  family: a\n";

export let repo;
export const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" }).trim();
export const put = (file, text) => {
  fs.mkdirSync(path.dirname(path.join(repo, file)), { recursive: true });
  fs.writeFileSync(path.join(repo, file), text);
};
export const read = (file) => fs.readFileSync(path.join(repo, ".planning/lessons", file), "utf8");
export const files = (folder) => {
  const dir = path.join(repo, ".planning/lessons", folder);
  return fs.existsSync(dir) ? fs.readdirSync(dir).sort() : [];
};
export const commit = (message) => {
  git("add", "-A", "--", ".", ":!.planning");
  git("commit", "-qm", message, "--allow-empty", "--no-verify");
  return git("rev-parse", "HEAD");
};

export function setup() {
  repo = fs.mkdtempSync(path.join(os.tmpdir(), "judge-"));
  git("init", "-q", "-b", "main");
  git("config", "user.name", "t");
  git("config", "user.email", "t@example.com");
  put("calc.py", "def add(a, b):\n    return a + b\n");
  commit("base");
  for (const file of ["routing_lookup.py"]) put(`.planning/orch/roles/${file}`, fs.readFileSync(path.join(HELPERS, file), "utf8"));
  put(".planning/orch/roles/models.yaml", JUDGE);
}
export const teardown = () => fs.rmSync(repo, { recursive: true, force: true });

/** A package whose review failed on one case per name, and was then merged. */
export function merged(id, names, { integrated = true, extra = {} } = {}) {
  const base = git("rev-parse", "HEAD");
  git("checkout", "-qb", `pkg/${id}`);
  put("calc.py", `def add(a, b, c=0):\n    return a + b  # ${id}\n`);
  const failedAt = commit(`${id} first try`);
  put("calc.py", `def add(a, b, c=0):\n    return a + b + c  # ${id}\n`);
  commit(`${id} fix`);
  git("checkout", "-q", "main");
  git("merge", "-q", "--no-ff", "--no-edit", `pkg/${id}`);
  const folder = path.join(repo, ".planning/reports", `${id}_review.md.cases`);
  const failed = names.map((name) => {
    put(`.planning/reports/${id}_review.md.cases/test_${name}.py`, `from calc import add\ndef test_${name}():\n    assert add(1, 2, 3) == 6  # ${name}\n`);
    return { folder, claim: "C1", quote: `add takes\nthree numbers (${name})`, run: `python3 -m pytest -q review_cases/test_${name}.py`, failed_at: failedAt, printed: "    E   assert 3 == 6\n    1 failed", ...extra };
  });
  put(`.planning/ledger/${id}.checks.json`, JSON.stringify({ review: { commit: failedAt, result: "PASS", failed } }));
  put(`.planning/ledger/${id}.package.yaml`, `id: ${id}\nobjective: "add three numbers (plan of ${id})"\ncontract:\n  - {id: C1, claim: "add takes three numbers"}\n`);
  put(`.planning/ledger/${id}.request.json`, JSON.stringify([`Make add take three numbers. (${id})`]));
  put(`.planning/ledger/${id}.md`, `## READY\nbase: main at ${base.slice(0, 7)}\n${integrated ? `## INTEGRATED\nscope: pkg/${id} -> main\ncommit: ${git("rev-parse", "HEAD")}\n` : ""}`);
}

/** A judge that answers every finding of a prompt with the next words of `plan`. */
export function judge(plan = () => "real", prevented = () => "yes") {
  const prompts = [];
  const ask = async (route, prompt) => {
    prompts.push({ route, prompt });
    const count = prompt.match(/^## Finding \d+$/gm).length;
    return JSON.stringify({ verdicts: Array.from({ length: count }, (_, i) => ({ finding: i + 1, verdict: plan(i), why: "because\nof this", plan: prevented(i), plan_why: "the plan says\nnothing of it" })) });
  };
  return { ask, prompts };
}
export const ANSWERS = ["real", "wrong", "far-fetched", "down", "nonsense"];
export const down = async () => {
  throw new Error("the model is not there");
};
export const run = (ask, date = "2026-12-30") => collect(repo, { ask, date });
