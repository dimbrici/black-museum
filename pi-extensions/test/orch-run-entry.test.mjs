// The orch_run tool as pi loads it, against a real Git repository and the real Python
// helpers: a package goes from its package file to the merge. Workers and herdr are faked.
//
// Needs pi (for its loader) and PyYAML (for the helpers). Without them it skips with an
// UNVERIFIED reason; the order of the steps is tested without either in run-package.test.mjs.

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, before, test } from "node:test";
import { readRequest } from "../lib/request.ts";
import { jitiStaticPath, packageEntry } from "./jiti-path.mjs";

const ENTRY = join(import.meta.dirname, "..", "orch-dispatch.ts");
const HELPERS = join(import.meta.dirname, "..", "..", "framework", "helpers");

let tool;
let openTool;
let dispatchTool;
let missing;
let root;
let repo;
const savedHome = process.env.ORCH_HOME;
const savedPath = process.env.PATH;

async function loadTools() {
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
      const faked = fakeCommand(cmd, args);
      if (faked) return faked;
      const r = spawnSync(cmd, args, { encoding: "utf8" });
      return { stdout: r.stdout, stderr: r.stderr, code: r.status };
    },
  });
  return ["orch_run", "orch_open", "orch_dispatch"].map((name) => tools.find((definition) => definition.name === name));
}

/** What the human typed in the Orchestrator's session. */
const typed = (...texts) => ({ getBranch: () => texts.map((content) => ({ type: "message", message: { role: "user", content } })) });

const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" }).trim();

function put(path, text) {
  mkdirSync(dirname(join(repo, path)), { recursive: true });
  writeFileSync(join(repo, path), text, "utf8");
}

before(async () => {
  try {
    [tool, openTool, dispatchTool] = await loadTools();
  } catch (cause) {
    missing = `pi loader not available (${cause.message})`;
  }
  if (spawnSync("python3", ["-c", "import yaml"]).status !== 0) missing ??= "PyYAML not available";

  root = mkdtempSync(join(tmpdir(), "orch-run-entry-test-"));
  repo = join(root, "repo");
  process.env.ORCH_HOME = join(root, "home");
  mkdirSync(join(root, "home", "relay"), { recursive: true });
  mkdirSync(join(root, "fake"));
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
      `report: ${join(root, "home", "T1.md")}`, "",
    ].join("\n"),
  );
  // Installed the way `bm` does it: the helpers sit beside the routing file.
  cpSync(HELPERS, join(repo, ".planning", "orch", "roles"), { recursive: true });
  cpSync(join(HELPERS, "..", "roles"), join(repo, ".planning", "orch", "roles"), { recursive: true });
  cpSync(join(HELPERS, "..", "skills"), join(repo, ".planning", "orch", "skills"), { recursive: true });
  cpSync(join(HELPERS, "relay-lib.sh"), join(repo, ".planning", "orch", "relay-lib.sh"));
  // The relays run for real, as their own processes. To them every worker is gone, so they end.
  writeFileSync(join(root, "fake", "herdr"), `#!/bin/sh\necho '{"error":{"code":"agent_not_found"}}' >&2\nexit 1\n`, { mode: 0o755 });
  process.env.PATH = `${join(root, "fake")}:${savedPath}`;
  put(".planning/orch/roles/models.yaml", "implementation:\n  provider: fake\n  model: coder\n  family: a\n  size: large\nresearch:\n  provider: fake\n  model: coder\n  family: a\nreviewer:\n  provider: fake\n  model: judge\n  family: b\n");
});

after(() => {
  if (savedHome === undefined) delete process.env.ORCH_HOME;
  else process.env.ORCH_HOME = savedHome;
  process.env.PATH = savedPath;
  rmSync(root, { recursive: true, force: true });
});

/** Only herdr, pi and the running relays are faked, and they answer from the files in `fake`. */
const fake = (name) => join(root, "fake", name);
const agentFile = (name) => fake(`${name}.json`);
let tabsCreated = 0;

function fakeCommand(cmd, args) {
  const answer = (value) => ({ stdout: JSON.stringify(value), stderr: "", code: 0 });
  if (cmd === "pgrep") return { stdout: "", stderr: "", code: 1 };
  if (cmd === "pi") return { stdout: "ready\n", stderr: "", code: 0 };
  if (cmd !== "herdr") return null;
  const [group, verb, name] = args;
  if (group === "tab" && verb === "create") tabsCreated += 1;
  if (group === "tab") return answer({ result: { root_pane: { pane_id: "w1:p1" }, tab: { tab_id: "w1:t1" } } });
  if (verb === "start") {
    const model = args[args.indexOf("--model") + 1].split("/")[1];
    writeFileSync(fake("session.jsonl"), JSON.stringify({ model }));
    writeFileSync(agentFile(name), "idle");
    writeFileSync(fake("last-start"), args.join(" "));
  }
  if (verb === "prompt") {
    writeFileSync(agentFile(name), "working");
    writeFileSync(fake("last-prompt"), args[3]);
  }
  if (verb === "get") {
    if (!existsSync(agentFile(name))) {
      return { stdout: "", stderr: JSON.stringify({ error: { code: "agent_not_found" } }), code: 1 };
    }
    const agent = { name, agent_status: readFileSync(agentFile(name), "utf8"), agent_session: { value: fake("session.jsonl") } };
    return answer({ result: { agent } });
  }
  return answer({});
}

/** What a worker leaves when it calls orch_report. */
function report(agent, path, text, result) {
  writeFileSync(path, text);
  writeFileSync(`${path}.result.json`, JSON.stringify(result));
  writeFileSync(agentFile(agent), "idle");
}

test("a medium-risk package goes from its package file to the merge, one call per report", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const call = async (params = {}) => {
    const result = await tool.execute("id", { id: "T1", ...params }, undefined, undefined, { cwd: repo, sessionManager: typed("make a work, and print `2.0s`") });
    return { outcome: result.details.outcome, text: result.content[0].text };
  };
  const packageReport = join(root, "home", "T1.md");

  const started = await call();
  assert.equal(started.outcome, "started", started.text);
  assert.match(started.text, /dispatched t1_executor role=implementation model=fake\/coder \(ok\)/);
  const brief = readFileSync(fake("last-prompt"), "utf8");
  assert.match(brief, /# Package T1: implementation brief/);
  assert.ok(brief.indexOf("> make a work, and print `2.0s`") < brief.indexOf("## Contract"), "the human's words come before the contract");
  assert.match(brief, /> make a work/);
  assert.equal((await call()).outcome, "waiting");

  const head = git("rev-parse", "pkg/T1");
  report("t1_executor", packageReport, "# Report\n\nC1: done\n\n## Spec coverage\n\nFeature A: src/a.py:1\n", { kind: "implementation", outcome: "ready", head_sha: head });
  const review = await call();
  assert.equal(review.outcome, "started", review.text);
  assert.match(review.text, /dispatched t1_review role=reviewer/);
  assert.match(readFileSync(fake("last-start"), "utf8"), /--orch-package T1/);
  assert.match(readFileSync(fake("last-prompt"), "utf8"), /> make a work, and print `2\.0s`/);

  const reviewFile = join(root, "home", "T1-review1.md");
  report("t1_review", reviewFile, "OK\n", { kind: "review", outcome: "pass", cases: [{ claim: "C1", quote: "make a work", run: "grep -q 'x = 1' src/a.py" }] });
  const waiting = await call();
  assert.equal(waiting.outcome, "needs_approval", waiting.text);

  const done = await call({ mergeApproval: "yes, merge it" });
  assert.equal(done.outcome, "integrated", done.text);
  assert.equal(git("log", "-1", "--format=%P").split(" ")[1], head);
  const states = readFileSync(join(repo, ".planning", "ledger", "T1.md"), "utf8").match(/^## .*/gm);
  assert.deepEqual(states, ["## IMPLEMENTING", "## REVIEWING", "## ACCEPTED", "## AWAITING_INTEGRATION", "## Merge authorized", "## INTEGRATED"]);
});

test("the orchestrator opens a package and does the work itself, in three calls", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed("add b") }];
  const opened = await openTool.execute("id", {
    objective: "add b",
    risk_answers: { clock: { answer: "no" }, same_moment: { answer: "no" }, cannot_undo: { answer: "no" }, access: { answer: "no" } },
    owned_paths: ["src/b.py"],
    contract: [{ claim: "b is there", evidence: "test -f src/b.py" }],
    checks: ["true"],
    specs_none: "no spec covers it",
  }, ...ctx);
  const { id } = opened.details;
  assert.deepEqual(readRequest(repo, id), ["add b"]);
  const began = await tool.execute("id", { id, self: true }, ...ctx);
  assert.equal(began.details.outcome, "own_work", began.content[0].text);
  const { own } = JSON.parse(readFileSync(join(repo, ".planning", "ledger", `${id}.lanes.json`), "utf8")).implementation;
  writeFileSync(join(own, "src", "b.py"), "b = 1\n");
  const done = await tool.execute("id", { id, shown: { C1: "the file is there" }, mergeApproval: "add b and merge it" }, ...ctx);
  assert.equal(done.details.outcome, "integrated", done.content[0].text);
  assert.equal(readFileSync(join(repo, "src", "b.py"), "utf8"), "b = 1\n");
  assert.ok(existsSync(join(root, "home", "reports", `${id}.md`)));
});

test("orch_open asks the risk questions that house-rules lists", (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const rules = readFileSync(join(HELPERS, "..", "skills", "house-rules", "SKILL.md"), "utf8");
  const questions = Object.entries(openTool.parameters.properties.risk_answers.properties);
  assert.equal(questions.length, 4);
  for (const [name, { description }] of questions) assert.ok(rules.includes(`| \`${name}\` | ${description} |`), name);
});

test("a dispatch refused because the name is taken opens no tab", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  writeFileSync(agentFile("t9_research"), "idle");
  const reportPath = join(root, "home", "T9.md");
  put("brief.md", `Look into it. Write your report to ${reportPath}\n`);
  const params = { role: "research", agent: "t9_research", briefPath: "brief.md", reportPath, relayTask: "T9-RESEARCH", tabLabel: "t9 - look into it" };
  const before = tabsCreated;
  await assert.rejects(dispatchTool.execute("id", params, undefined, undefined, { cwd: repo }), /already exists/);
  assert.equal(tabsCreated, before);
});
