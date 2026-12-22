// The orch_finish tool as pi loads it, against a real Git repository and the real Python
// helpers: a reviewed package goes from "the reviewer passed" to "merged" in one call.
//
// Needs pi (for its loader) and PyYAML (for the helpers). Without them it skips with an
// UNVERIFIED reason; the order of the steps is tested without either in orch-finish.test.mjs.

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, before, test } from "node:test";
import { jitiStaticPath } from "./jiti-path.mjs";

const ENTRY = join(import.meta.dirname, "..", "orch-dispatch.ts");
const HELPERS = join(import.meta.dirname, "..", "..", "framework", "helpers");

let tool;
let missing;
let root;
let repo;
const savedHome = process.env.ORCH_HOME;

/** The file a package's bare import resolves to, read from its own package.json. */
function packageEntry(dir) {
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  const exported = pkg.exports?.["."];
  const target = typeof exported === "string" ? exported : (exported?.import ?? exported?.default ?? pkg.main);
  return join(dir, target);
}

async function loadTool() {
  const jitiStatic = jitiStaticPath();
  const piNodeModules = resolve(dirname(jitiStatic), "..", "..");
  const { createJiti } = await import(jitiStatic);
  const jiti = createJiti(import.meta.url, {
    moduleCache: false,
    alias: {
      typebox: packageEntry(join(piNodeModules, "typebox")),
      "@earendil-works/pi-ai": packageEntry(join(piNodeModules, "@earendil-works", "pi-ai")),
    },
  });
  const factory = await jiti.import(ENTRY, { default: true });
  const tools = [];
  factory({
    registerTool: (definition) => tools.push(definition),
    on: () => {},
    getSessionName: () => "orchestrator",
    exec: async (cmd, args) => {
      const r = spawnSync(cmd, args, { encoding: "utf8" });
      return { stdout: r.stdout, stderr: r.stderr, code: r.status };
    },
  });
  return tools.find((definition) => definition.name === "orch_finish");
}

const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" }).trim();

function put(path, text) {
  mkdirSync(dirname(join(repo, path)), { recursive: true });
  writeFileSync(join(repo, path), text, "utf8");
}

before(async () => {
  try {
    tool = await loadTool();
  } catch (cause) {
    missing = `pi loader not available (${cause.message})`;
  }
  if (spawnSync("python3", ["-c", "import yaml"]).status !== 0) missing ??= "PyYAML not available";

  root = mkdtempSync(join(tmpdir(), "orch-finish-entry-test-"));
  repo = join(root, "repo");
  process.env.ORCH_HOME = join(root, "home");
  mkdirSync(join(root, "home", "relay"), { recursive: true });
  mkdirSync(repo);
  git("init", "-q", "-b", "main");
  git("config", "user.name", "Test");
  git("config", "user.email", "test@example.com");
  git("config", "commit.gpgsign", "false");
  put("README.md", "hi\n");
  git("add", "-A");
  git("commit", "-qm", "init");
  git("checkout", "-qb", "pkg/T1");
  put("src/a.py", "x = 1\n");
  git("add", "-A");
  git("commit", "-qm", "work");
  git("checkout", "-q", "main");
  put(".planning/specs/s.md", "# Spec\n\n## Feature A\n\ntext\n");
  put(
    ".planning/ledger/T1.package.yaml",
    [
      "id: T1", "objective: do it", "risk: MEDIUM", "base: main", "branch: pkg/T1", "owned_paths: [src/a.py]",
      'specs: [".planning/specs/s.md#Feature A"]', "contract:", '  - {id: C1, claim: "a works", evidence: "true"}',
      // What a Python test run leaves behind.
      'checks: ["mkdir -p src/__pycache__ && touch src/__pycache__/a.pyc"]',
      `report: ${join(root, "T1.md")}`, "",
    ].join("\n"),
  );
  // Installed the way `bm` does it: the helpers sit beside the routing file.
  cpSync(HELPERS, join(repo, ".planning", "orch", "roles"), { recursive: true });
  put(".planning/orch/roles/models.yaml", "implementation:\n  size: large\n");
});

after(() => {
  if (savedHome === undefined) delete process.env.ORCH_HOME;
  else process.env.ORCH_HOME = savedHome;
  rmSync(root, { recursive: true, force: true });
});

test("a reviewed package is merged and recorded in one call", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const python = (script, ...args) => execFileSync("python3", [join(HELPERS, script), repo, "T1", ...args], { encoding: "utf8" });
  // What the dispatches and orch_check_handoff leave behind.
  python("prepare_worktree.py");
  const head = git("rev-parse", "pkg/T1");
  put(".planning/ledger/T1.checks.json", JSON.stringify({ handoff: { commit: head } }));
  const snapshot = join(root, "home", "relay", "T1-REVIEW.snapshot.json");
  python("review_snapshot.py", "take", snapshot);
  const reviewFile = join(root, "T1-review.md");
  writeFileSync(reviewFile, "OK\n");
  writeFileSync(`${reviewFile}.result.json`, JSON.stringify({ kind: "review", outcome: "pass" }));
  writeFileSync(join(root, "home", "relay", "T1.last-review.json"), JSON.stringify({ snapshot, reviewFile }));

  const call = (params) => tool.execute("id", { id: "T1", ...params }, undefined, undefined, { cwd: repo });
  const waiting = await call({});
  assert.equal(waiting.details.outcome, "needs_approval", waiting.content[0].text);
  assert.notEqual(git("log", "-1", "--format=%P").split(" ").length, 2);

  const done = await call({ mergeApproval: "yes, merge it" });
  assert.equal(done.details.outcome, "integrated", done.content[0].text);
  assert.equal(git("log", "-1", "--format=%P").split(" ")[1], head);
  assert.match(readFileSync(join(repo, ".planning", "ledger", "T1.md"), "utf8"), /## INTEGRATED/);
});
