// The bm_next tool as pi loads it, against a real Git repository and the real Python
// helpers: a package goes from its package file to the merge. Workers and herdr are faked.
//
// Needs pi (for its loader) and PyYAML (for the helpers). Without them it skips with an
// UNVERIFIED reason; the order of the steps is tested without either in run-package.test.mjs.

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, before, beforeEach, describe, test } from "node:test";
import { inboxDir } from "../lib/orch-home.mjs";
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
  const starts = [];
  factory({
    registerTool: (definition) => tools.push(definition),
    on: (event, handler) => event === "session_start" && starts.push(handler),
    getSessionName: () => "orchestrator",
    exec: async (cmd, args) => {
      const faked = fakeCommand(cmd, args);
      if (faked) return faked;
      const r = spawnSync(cmd, args, { encoding: "utf8" });
      return { stdout: r.stdout, stderr: r.stderr, code: r.status };
    },
  });
  for (const start of starts) await start({}, {});
  return ["bm_next", "bm_open", "orch_consult"].map((name) => tools.find((definition) => definition.name === name));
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
  put(".planning/orch/roles/models.yaml", "implementation:\n  provider: fake\n  model: coder\n  family: a\n  size: large\nresearch:\n  provider: fake\n  model: coder\n  family: a\nreviewer:\n  provider: fake\n  model: judge\n  family: b\nghost:\n  provider: fake\n  model: coder\n  family: a\n");
});

after(() => {
  if (savedHome === undefined) delete process.env.ORCH_HOME;
  else process.env.ORCH_HOME = savedHome;
  process.env.PATH = savedPath;
  // The relays of the last dispatches may still be writing there. Their scripts are in `root`.
  spawnSync("pkill", ["-f", root]);
  rmSync(root, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
});

/** Only herdr, pi and the running relays are faked, and they answer from the files in `fake`. */
const fake = (name) => join(root, "fake", name);
const agentFile = (name) => fake(`${name}.json`);
let tabsCreated = 0;
/** Every herdr command, as the extension gave it. */
const herdrCalls = [];
/** What the fake herdr does wrong for the next dispatch. */
let trouble = {};

function fakeCommand(cmd, args) {
  const answer = (value) => ({ stdout: JSON.stringify(value), stderr: "", code: 0 });
  if (cmd === "pgrep") return trouble.relayRuns ? { stdout: "4242\n", stderr: "", code: 0 } : { stdout: "", stderr: "", code: 1 };
  if (cmd === "pi" || (cmd === "/usr/bin/env" && args.includes("pi"))) {
    const piArgs = cmd === "pi" ? args : args.slice(args.indexOf("pi") + 1);
    const refused = trouble.refuseModels ?? [];
    if (piArgs.includes("--print")) {
      const model = piArgs[piArgs.indexOf("--model") + 1] ?? "";
      if (refused.includes(model)) return { stdout: "", stderr: "400 insufficient credits\n", code: 1 };
      return { stdout: "PROBE_OK\n", stderr: "", code: 0 };
    }
    const provider = piArgs[piArgs.indexOf("--provider") + 1] ?? "";
    if (refused.some((model) => model.startsWith(`${provider}/`))) {
      return { stdout: "not_ready\n", stderr: "not ready\n", code: 1 };
    }
    return { stdout: "ready\n", stderr: "", code: 0 };
  }
  if (cmd !== "herdr") return null;
  const [group, verb, name] = args;
  herdrCalls.push(args);
  if (group === "tab" && verb === "create") tabsCreated += 1;
  if (group === "tab") return answer({ result: { root_pane: { pane_id: "w1:p1" }, tab: { tab_id: "w1:t1" } } });
  if (verb === "start") {
    const model = trouble.model ?? args[args.indexOf("--model") + 1].split("/")[1];
    writeFileSync(fake("session.jsonl"), JSON.stringify({ model }));
    writeFileSync(agentFile(name), "idle");
    writeFileSync(fake("last-start"), args.join(" "));
  }
  if (verb === "prompt" && trouble.dropPrompts > 0) {
    trouble.dropPrompts -= 1;
    return trouble.refusal ? { stdout: "", stderr: trouble.refusal, code: 1 } : answer({});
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

const modelsFile = () => join(repo, ".planning", "orch", "roles", "models.yaml");
const modelsWith = (extra) => readFileSync(modelsFile(), "utf8") + extra;
const backItUp = "reviewer_backup:\n  provider: fake\n  model: backup\n  thinking: high\n  family: c\n";

function putPackage(id, risk = "MEDIUM") {
  const branch = `pkg/${id}`;
  const src = `src/${id.toLowerCase()}.py`;
  const reportPath = join(root, "home", `${id}.md`);
  git("checkout", "-qb", branch);
  put(src, "v = 1\n");
  git("add", src);
  git("commit", "-qm", `work ${id}`);
  const head = git("rev-parse", branch);
  git("checkout", "-q", "main");
  put(
    `.planning/ledger/${id}.package.yaml`,
    [
      `id: ${id}`, `objective: do ${id}`, `risk: ${risk}`, "base: main", `branch: ${branch}`, `owned_paths: [${src}]`,
      'specs: [".planning/specs/s.md#Feature A"]', "contract:", '  - {id: C1, claim: "a works", evidence: "true"}',
      'checks: ["true"]',
      `report: ${reportPath}`, "",
    ].join("\n"),
  );
  return { src, reportPath, head };
}

/** A package whose implementation is reported ready, so the next bm_next call starts the reviewer. */
async function packageReadyForReview(id) {
  const { src, reportPath, head } = putPackage(id);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed(`do ${id}`) }];
  const call = async () => {
    const result = await tool.execute("id", { id }, ...ctx);
    return { outcome: result.details.outcome, text: result.content[0].text };
  };
  trouble = {};
  const started = await call();
  assert.equal(started.outcome, "started", started.text);
  report(`${id.toLowerCase()}_executor`, reportPath, `# Report\n\nC1: done\n\n## Spec coverage\n\nFeature A: ${src}:1\n`, {
    kind: "implementation", outcome: "ready", head_sha: head,
  });
  return call;
}

test("when the reviewer model is not ready, an assigned ready backup runs and the reply says so", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const original = readFileSync(modelsFile(), "utf8");
  const call = await packageReadyForReview("T51");
  try {
    writeFileSync(modelsFile(), modelsWith(backItUp));
    trouble = { refuseModels: ["fake/judge"] };
    const review = await call();
    assert.equal(review.outcome, "started", review.text);
    assert.match(review.text, /^note: reviewer model fake\/judge was not ready .*using reviewer_backup fake\/backup$/m);
    assert.match(review.text, /not_ready/);
    assert.match(review.text, /400 insufficient credits/);
    assert.match(review.text, /dispatched t51_review role=reviewer model=fake\/backup \(ok\)/);
    const start = readFileSync(fake("last-start"), "utf8");
    assert.match(start, /--model fake\/backup/);
    assert.match(start, /--thinking high/);
  } finally {
    writeFileSync(modelsFile(), original);
  }
});

test("without reviewer_backup a not-ready reviewer is refused and nothing starts", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const call = await packageReadyForReview("T52");
  const tabs = tabsCreated;
  const lastStart = readFileSync(fake("last-start"), "utf8");
  trouble = { refuseModels: ["fake/judge"] };
  await assert.rejects(call(), /provider 'fake' is not ready.*No substitution is made/s);
  assert.equal(tabsCreated, tabs);
  assert.equal(readFileSync(fake("last-start"), "utf8"), lastStart);
  assert.equal(existsSync(agentFile("t52_review")), false);
});

test("when the backup is not ready either, nothing starts and the error names both models", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const original = readFileSync(modelsFile(), "utf8");
  const call = await packageReadyForReview("T53");
  try {
    writeFileSync(modelsFile(), modelsWith(backItUp));
    trouble = { refuseModels: ["fake/judge", "fake/backup"] };
    const tabs = tabsCreated;
    const lastStart = readFileSync(fake("last-start"), "utf8");
    await assert.rejects(call(), (err) => {
      assert.match(err.message, /fake\/judge/);
      assert.match(err.message, /fake\/backup/);
      assert.match(err.message, /400 insufficient credits/);
      return true;
    });
    assert.equal(tabsCreated, tabs);
    assert.equal(readFileSync(fake("last-start"), "utf8"), lastStart);
    assert.equal(existsSync(agentFile("t53_review")), false);
  } finally {
    writeFileSync(modelsFile(), original);
    trouble = {};
  }
});

test("when the reviewer is not ready and reviewer_backup is half-written, the error names the primary model and its refusal", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const original = readFileSync(modelsFile(), "utf8");
  const call = await packageReadyForReview("T55");
  try {
    writeFileSync(modelsFile(), modelsWith("reviewer_backup:\n  provider: fake\n  family: c\n"));
    trouble = { refuseModels: ["fake/judge"] };
    const tabs = tabsCreated;
    const lastStart = readFileSync(fake("last-start"), "utf8");
    await assert.rejects(call(), (err) => {
      assert.match(err.message, /fake\/judge/);
      assert.match(err.message, /400 insufficient credits/);
      assert.match(err.message, /reviewer_backup/);
      assert.match(err.message, /no model/);
      return true;
    });
    assert.equal(tabsCreated, tabs);
    assert.equal(readFileSync(fake("last-start"), "utf8"), lastStart);
    assert.equal(existsSync(agentFile("t55_review")), false);
  } finally {
    writeFileSync(modelsFile(), original);
    trouble = {};
  }
});

test("a HIGH-risk backup of the executor's family is refused with the primary's reason, and nothing starts", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const original = readFileSync(modelsFile(), "utf8");
  const id = "T56";
  putPackage(id, "HIGH");
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed(`do ${id}`) }];
  try {
    writeFileSync(
      modelsFile(),
      modelsWith("reviewer_backup:\n  provider: fake\n  model: backup\n  thinking: high\n  family: a\n"),
    );
    trouble = { refuseModels: ["fake/judge"] };
    const tabs = tabsCreated;
    const lastStart = readFileSync(fake("last-start"), "utf8");
    await assert.rejects(tool.execute("id", { id }, ...ctx), (err) => {
      assert.match(err.message, /reviewer_backup family a equals the executor family a/);
      assert.match(err.message, /fake\/judge/);
      assert.match(err.message, /400 insufficient credits/);
      return true;
    });
    assert.equal(tabsCreated, tabs);
    assert.equal(readFileSync(fake("last-start"), "utf8"), lastStart);
    assert.equal(existsSync(agentFile("t56_readback")), false);
  } finally {
    writeFileSync(modelsFile(), original);
    trouble = {};
  }
});

test("a broken reviewer route is still an error even with a ready backup", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const original = readFileSync(modelsFile(), "utf8");
  const call = await packageReadyForReview("T54");
  try {
    writeFileSync(
      modelsFile(),
      original.replace(/reviewer:\n(?:  .*\n)+/, "reviewer:\n  provider: fake\n  family: b\n") + backItUp,
    );
    trouble = { refuseModels: ["fake/judge"] };
    const tabs = tabsCreated;
    await assert.rejects(call());
    assert.equal(tabsCreated, tabs);
    assert.equal(existsSync(agentFile("t54_review")), false);
  } finally {
    writeFileSync(modelsFile(), original);
    trouble = {};
  }
});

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

  // The worker ended its turn while its own long command runs: nobody has to step in.
  const run = join(root, "home", "runs", "run-command", "t1_executor", "r1");
  mkdirSync(run, { recursive: true });
  writeFileSync(join(run, "owner.json"), JSON.stringify({ session_file: fake("session.jsonl") }));
  writeFileSync(join(run, "pid"), `${process.pid}\n`);
  writeFileSync(join(run, "relay_pid"), `${process.pid}\n`);
  writeFileSync(agentFile("t1_executor"), "idle");
  assert.match((await call()).text, /t1_executor is still working/);
  // A question is for the Orchestrator now, whatever the command does.
  report("t1_executor", packageReport, "", { kind: "implementation", outcome: "question", reason: "Which schema?" });
  assert.match((await call()).text, /Which schema\?/);
  rmSync(`${packageReport}.result.json`);
  rmSync(run, { recursive: true });
  assert.match((await call()).text, /t1_executor is idle and has not reported/);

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

/** Fill in the plan, as the Orchestrator does: text under a heading, the rest of the file stays. */
function fillPlan(path, sections) {
  let text = readFileSync(join(repo, path), "utf8");
  for (const [heading, body] of Object.entries(sections)) {
    assert.ok(text.includes(`\n## ${heading}\n`), heading);
    text = text.replace(new RegExp(`(\n## ${heading}\n)[^]*?(?=\n## |$)`), (_, head) => `${head}\n${body}\n`);
  }
  put(path, text);
}

const ADD_B = {
  Goal: "add b",
  "Risk answers": '- clock: no\n- same_moment: no\n- cannot_undo: no\n- access: no\n- exact_result: yes "add b"\n- one_place: yes "add b"',
  Files: "- src/b.py",
  "What must be true": "- b is there\n  shown by: test -f src/b.py",
  Specs: "none: no spec covers it",
  Checks: "- true",
};

test("the orchestrator fills in a plan and does the work itself", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed("add b") }];
  const planned = await openTool.execute("id", { type: "task" }, ...ctx);
  const { id, path } = planned.details;
  assert.ok(planned.content[0].text.includes(readFileSync(join(repo, path), "utf8")));
  fillPlan(path, ADD_B);
  const began = await tool.execute("id", { id, self: true }, ...ctx);
  assert.equal(began.details.outcome, "own_work", began.content[0].text);
  assert.match(began.content[0].text, new RegExp(`${id} is open: branch pkg/${id}`));
  assert.deepEqual(readRequest(repo, id), ["add b"]);
  const { own } = JSON.parse(readFileSync(join(repo, ".planning", "ledger", `${id}.lanes.json`), "utf8")).implementation;
  writeFileSync(join(own, "src", "b.py"), "b = 1\n");
  const done = await tool.execute("id", { id, shown: { C1: "the file is there" }, mergeApproval: "add b and merge it" }, ...ctx);
  assert.equal(done.details.outcome, "integrated", done.content[0].text);
  assert.equal(readFileSync(join(repo, "src", "b.py"), "utf8"), "b = 1\n");
  assert.ok(existsSync(join(root, "home", "reports", `${id}.md`)));
});

test("a refused plan names everything at once, and is not tried again until it changes", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed("add c") }];
  const { id, path } = (await openTool.execute("id", { type: "task" }, ...ctx)).details;
  const run = () => tool.execute("id", { id, self: true }, ...ctx);
  fillPlan(path, { ...ADD_B, Goal: "...", Files: "src/c.py and its test" });
  await assert.rejects(run(), (error) => {
    for (const words of [/## Goal is empty/, /src\/c\.py and its test/, /How to write what was refused:[^]*## Files\nEvery file or folder/, /plan-guide\.md/, new RegExp(`call bm_next for ${id} again`)]) assert.match(error.message, words);
    return true;
  });
  await assert.rejects(run(), /the same as when it was refused[^]*## Goal is empty/);
  const checks = join(repo, ".planning", "orch", "roles", "checks.yaml");
  appendFileSync(checks, "# changed by the human\n");
  await assert.rejects(run(), /How to write what was refused/);
  assert.equal(existsSync(join(repo, ".planning", "ledger", `${id}.package.yaml`)), false);
  fillPlan(path, { ...ADD_B, Goal: "add c", Files: "- src/c.py", "Risk answers": ADD_B["Risk answers"].replaceAll("add b", "add c") });
  assert.equal((await run()).details.outcome, "own_work");
});

test("a quote nobody finds counts as no instead of closing the door", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed("add b") }];
  const { id, path } = (await openTool.execute("id", { type: "task" }, ...ctx)).details;
  fillPlan(path, { ...ADD_B, "Risk answers": ADD_B["Risk answers"].replace('exact_result: yes "add b"', 'exact_result: yes "a rule from the code"') });
  const got = await tool.execute("id", { id }, ...ctx);
  assert.match(got.content[0].text, new RegExp(`${id} is open: .*medium-risk`));
  assert.match(got.content[0].text, /note: exact_result counts as no: its quote is not in the human's messages/);
});

test("a refusal that the repository caused is tried again with the same plan", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed("add b") }];
  const { id, path } = (await openTool.execute("id", { type: "task" }, ...ctx)).details;
  fillPlan(path, ADD_B);
  const run = () => tool.execute("id", { id, self: true }, ...ctx);
  git("checkout", "-q", "--detach");
  await assert.rejects(run(), /on no branch/);
  git("checkout", "-q", "main");
  assert.equal((await run()).details.outcome, "own_work");
});

test("a correction carries on from the plan of the package it replaces", async (t) => {
  if (missing) return t.skip(`UNVERIFIED: ${missing}`);
  const ctx = [undefined, undefined, { cwd: repo, sessionManager: typed("add b") }];
  const first = (await openTool.execute("id", { type: "task" }, ...ctx)).details;
  fillPlan(first.path, ADD_B);
  await tool.execute("id", { id: first.id, self: true }, ...ctx);
  const second = (await openTool.execute("id", { type: "correction", replaces: first.id }, ...ctx)).details;
  fillPlan(second.path, { Files: "- src/b.py\n- src/d.py" });
  const got = await tool.execute("id", { id: second.id, self: true }, ...ctx);
  assert.match(got.content[0].text, new RegExp(`It replaces ${first.id}`));
  assert.match(readFileSync(join(repo, ".planning", "ledger", `${second.id}.md`), "utf8"), /changed: owned_paths/);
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

describe("orch_consult", () => {
  const dispatch = async (n, extra = {}) => {
    const reportPath = join(root, "home", `D${n}.md`);
    put(`brief-d${n}.md`, `Look into it. Write your report to ${reportPath}\n`);
    herdrCalls.length = 0;
    const agent = `d${n}_research`;
    const params = {
      role: "research", agent, briefPath: `brief-d${n}.md`, reportPath, relayTask: `D${n}-RESEARCH`,
      tabLabel: `d${n} - look into it`, confirmMs: 1_000, ...extra,
    };
    const result = await dispatchTool.execute("id", params, undefined, undefined, { cwd: repo });
    return { reportPath, agent, text: result.content[0].text, details: result.details };
  };
  const call = (group, verb) => herdrCalls.find((args) => args[0] === group && args[1] === verb);
  const prompts = () => herdrCalls.filter((args) => args[1] === "prompt").length;

  beforeEach(() => {
    trouble = {};
  });

  test("starts the worker on the model of its role, and says so in two lines", async (t) => {
    if (missing) return t.skip(`UNVERIFIED: ${missing}`);
    const { reportPath, agent, text, details } = await dispatch(1, { workspace: "wB" });
    assert.deepEqual(call("tab", "create"), ["tab", "create", "--cwd", repo, "--label", "d1 - look into it", "--workspace", "wB"]);
    const start = call("agent", "start");
    const skillsFrom = start.indexOf("--skill");
    assert.deepEqual(start.slice(0, skillsFrom), [
      "agent", "start", agent, "--kind", "pi", "--pane", "w1:p1", "--", "--model", "fake/coder", "--orch-role", "research",
      "--orch-result", `${reportPath}.result.json`, "--orch-kind", "other", "--name", agent,
    ]);
    assert.deepEqual(start.slice(skillsFrom), details.skills.flatMap((path) => ["--skill", path]));
    assert.ok(details.skills.length > 0);
    assert.equal(prompts(), 1);
    assert.equal(text.split("\n").length, 2, text);
    assert.match(text, /^dispatched d1_research role=research model=fake\/coder \(ok\) pane=w1:p1 tab=w1:t1 state=working$/m);
    assert.deepEqual([details.promptRetried, details.turnStarted, details.modelConfirmed], [false, true, true]);
    // The relay files its events where the Orchestrator's inbox reads them.
    assert.ok(readFileSync(details.relayScript, "utf8").includes(`\nORCH_EVENTS_DIR='${inboxDir(repo)}'\n`));
  });

  test("a pane that is given is used, and no tab is opened", async (t) => {
    if (missing) return t.skip(`UNVERIFIED: ${missing}`);
    const { text } = await dispatch(2, { pane: "w9:p9", tabLabel: undefined });
    assert.equal(call("tab", "create"), undefined);
    assert.match(text, /pane=w9:p9 state=working/);
  });

  for (const [n, how, refusal] of [[3, "is dropped", undefined], [4, "is refused because the session is not ready", "agent_not_ready"]]) {
    test(`a prompt that ${how} is sent once more`, async (t) => {
      if (missing) return t.skip(`UNVERIFIED: ${missing}`);
      trouble = { dropPrompts: 1, refusal };
      const { text, details } = await dispatch(n);
      assert.equal(prompts(), 2);
      assert.match(text, /note: the prompt was resubmitted once/);
      assert.deepEqual([details.promptAccepted, details.promptRetried, details.turnStarted], [true, true, true]);
    });
  }

  test("a prompt that fails for another reason is not sent again, and the reply warns", async (t) => {
    if (missing) return t.skip(`UNVERIFIED: ${missing}`);
    trouble = { dropPrompts: 1, refusal: "no such pane" };
    const { text } = await dispatch(5);
    assert.equal(prompts(), 1);
    assert.match(text, /WARNING: prompt rejected: no such pane/);
    assert.match(text, /WARNING: no working\/blocked\/done state was observed/);
  });

  test("a session on another model is reported", async (t) => {
    if (missing) return t.skip(`UNVERIFIED: ${missing}`);
    trouble = { model: "other" };
    const { text, details } = await dispatch(6);
    assert.match(text, /\(MISMATCH\)/);
    assert.match(text, /WARNING: the live session is NOT on the assigned model/);
    assert.equal(details.modelConfirmed, false);
  });

  for (const [what, extra, why, how = {}] of [
    ["a report in another project's folder", { reportPath: "/tmp/orch/other/x.md" }, /refused/],
    ["a bad name", { agent: "Research One" }, /refused/],
    ["neither a pane nor a tab label", { tabLabel: undefined }, /give either pane/],
    ["a role with no skills", { role: "ghost" }, /ghost/],
    ["a task whose earlier relay still runs", { relayTask: "D1-RESEARCH" }, /still has a live watcher/, { relayRuns: true }],
  ]) {
    test(`${what} is refused before anything starts`, async (t) => {
      if (missing) return t.skip(`UNVERIFIED: ${missing}`);
      trouble = how;
      await assert.rejects(dispatch(7, extra), why);
      assert.equal(call("agent", "start"), undefined);
      assert.equal(call("tab", "create"), undefined);
    });
  }

  test("a brief that names another report is refused before anything starts, unless the call allows it", async (t) => {
    if (missing) return t.skip(`UNVERIFIED: ${missing}`);
    const reportPath = join(root, "home", "ELSEWHERE.md");
    await assert.rejects(dispatch(8, { reportPath }), /reportPath/);
    assert.equal(call("tab", "create"), undefined);
    await dispatch(8, { reportPath, allowUnmatchedBrief: true });
    assert.ok(call("agent", "start"));
  });

  test("only the reviewer has a backup: another role still refuses when its model is not ready", async (t) => {
    if (missing) return t.skip(`UNVERIFIED: ${missing}`);
    const original = readFileSync(modelsFile(), "utf8");
    try {
      writeFileSync(modelsFile(), modelsWith(backItUp));
      trouble = { refuseModels: ["fake/coder"] };
      const tabs = tabsCreated;
      await assert.rejects(dispatch(9), /not ready/);
      assert.equal(call("tab", "create"), undefined);
      assert.equal(call("agent", "start"), undefined);
      assert.equal(tabsCreated, tabs);
    } finally {
      writeFileSync(modelsFile(), original);
      trouble = {};
    }
  });
});
