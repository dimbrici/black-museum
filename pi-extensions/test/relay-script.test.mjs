// Tests for the generated dispatch relay script.
//
// The script is rendered, written to a temp dir, and run under real `bash` with a
// stub `herdr` first on PATH. The stub answers `agent get` from a file the test
// rewrites between polls, and records every `agent prompt` call, so the test counts
// events instead of trusting the log.

import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import {
  renameSync,
  chmodSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";

import { relayScript, shellQuote, briefMismatch } from "../lib/relay-script.mjs";
import { findRelayLib as relayLib, RELAY_LIB_HINT } from "./orch-test-home.mjs";
import { forAllAsync, gen } from "./property.mjs";

const SESSION_TURN = join(import.meta.dirname, "..", "lib", "session-turn.mjs");

const RELAY_LIB_SOURCE = relayLib();

let box;

beforeEach(() => {
  box = makeBox();
});

// The relay runs in its own process group, so killing the group also takes the
// children it may be waiting on (a herdr wait, the guard's sleep). Killing the bash
// process alone left those writing into the box while teardown removed it.
function killRelay(relay) {
  if (!relay || relay.exitCode !== null) return;
  try {
    process.kill(-relay.pid, "SIGKILL");
  } catch {
    relay.kill("SIGKILL");
  }
}

afterEach(() => {
  killRelay(box.relay);
  // The inbox starts unwritable on purpose: make it removable again before teardown.
  for (const sub of ["pending", "processed"]) {
    try {
      chmodSync(join(box.inbox, sub), 0o755);
    } catch {}
  }
  rmSync(box.root, { recursive: true, force: true });
});

function makeBox() {
  const root = mkdtempSync(join(tmpdir(), "relay-script-test-"));
  const box = {
    root,
    binDir: join(root, "bin"),
    stateFile: join(root, "state.json"),
    promptsFile: join(root, "prompts.log"),
    report: join(root, "report.md"),
    result: join(root, "report.md.result.json"),
    stamp: join(root, "armed.stamp"),
    log: join(root, "relay.log"),
    lib: join(root, "relay-lib.sh"),
    // A space, as in a repository called "my repo".
    inbox: join(root, "my inbox"),
    session: join(root, "session.jsonl"),
    waitsFile: join(root, "waits.log"),
    finalDir: join(root, "final"),
    runs: join(root, "runs"),
    armedAt: Date.now() - 1000,
  };
  mkdirSync(box.finalDir);
  mkdirSync(box.binDir);
  // Every test owns its inbox: without this a relay would write into the production
  // directory. It starts unwritable, so the generated relay falls back to the text
  // prompt and the assertions below keep proving that transport. box.openInbox()
  // switches the same relay onto the inbox path.
  mkdirSync(join(box.inbox, "pending"), { recursive: true });
  mkdirSync(join(box.inbox, "processed"), { recursive: true });
  chmodSync(join(box.inbox, "pending"), 0o500);
  chmodSync(join(box.inbox, "processed"), 0o500);
  box.openInbox = () => {
    chmodSync(join(box.inbox, "pending"), 0o755);
    chmodSync(join(box.inbox, "processed"), 0o755);
  };
  box.inboxEvents = () => {
    const directory = join(box.inbox, "pending");
    if (!existsSync(directory)) return [];
    return readdirSync(directory)
      .filter((name) => name.endsWith(".json"))
      .map((name) => JSON.parse(readFileSync(join(directory, name), "utf8")));
  };
  // The library under test is copied unchanged, so the test proves the real helpers.
  assert.ok(RELAY_LIB_SOURCE, `no relay-lib.sh found: ${RELAY_LIB_HINT}`);
  copyFileSync(RELAY_LIB_SOURCE, box.lib);
  // `herdr` must answer `agent get` with the file the test rewrites, and `agent list`
  // with a registry. Prompts are recorded, never delivered.
  writeFileSync(
    join(box.binDir, "herdr"),
    `#!/usr/bin/env bash
if [ "$1$2" = "agentget" ] || [ "$2" = "get" ]; then
  if [ -f "${box.root}/get-hangs" ]; then exec sleep 1000; fi
  cat "${box.stateFile}"
  exit 0
fi
if [ "$2" = "list" ]; then
  printf '{"result":{"agents":[]}}\\n'
  exit 0
fi
if [ "$2" = "prompt" ]; then
  printf '%s\\t%s\\n' "$3" "$4" >> "${box.promptsFile}"
  exit 0
fi
if [ "$2" = "wait" ]; then
  # Real herdr blocks until the state matches; the stub times out at once, as herdr
  # does on --timeout: exit 1 with a timeout error. Two failure modes on demand:
  # a wait that never returns, and one that fails instantly with a non-timeout error.
  shift 2
  printf '%s\\n' "$*" >> "${box.waitsFile}"
  if [ -f "${box.root}/wait-hangs" ]; then exec sleep 1000; fi
  if [ -f "${box.root}/wait-fails" ]; then
    printf '{"error":{"code":"agent_not_found","message":"agent target not found"}}\\n'
    exit 1
  fi
  sleep 0.05
  printf '{"error":{"code":"timeout","message":"timed out waiting for agent status"}}\\n'
  exit 1
fi
exit 0
`,
    "utf8",
  );
  chmodSync(join(box.binDir, "herdr"), 0o755);
  const withSession = (agent) => ({ ...agent, agent_session: { agent: "pi", kind: "path", value: box.session } });
  writeFileSync(box.stateFile, JSON.stringify({ result: { agent: withSession({ agent_status: "working" }) } }), "utf8");
  writeFileSync(box.stamp, "", "utf8");
  box.prompts = () =>
    existsPrompts(box) ? readFileSync(box.promptsFile, "utf8").trim().split("\n").filter(Boolean) : [];
  box.state = (agent) => {
    writeFileSync(box.stateFile, JSON.stringify({ result: { agent: withSession(agent) } }), "utf8");
  };
  box.gone = () =>
    writeFileSync(box.stateFile, JSON.stringify({ error: { code: "agent_not_found", message: "no such agent" } }), "utf8");
  box.unparseable = () => writeFileSync(box.stateFile, "this is not json at all", "utf8");
  box.withReport = (body) => {
    writeFileSync(box.report, `body\n${body}\n`, "utf8");
    spawnSync("touch", ["-t", "203001010000.00", box.report]);
  };
  let resultTick = 0;
  box.writeResult = (fields) => {
    // Each call bumps mtime by a distinct second in the future so two rapid results
    // in one test always get distinct `result-<mtime>` ids.
    resultTick += 1;
    const payload = { kind: "implementation", outcome: "ready", head_sha: null, reason: null, summary: "all green", by: "orch_report", ...fields };
    const temp = `${box.result}.tmp`;
    writeFileSync(temp, `${JSON.stringify(payload)}\n`, "utf8");
    const stamp = new Date(Date.now() + resultTick * 2000);
    const pad = (n) => String(n).padStart(2, "0");
    const touchTs = `${stamp.getFullYear()}${pad(stamp.getMonth() + 1)}${pad(stamp.getDate())}${pad(stamp.getHours())}${pad(stamp.getMinutes())}.${pad(stamp.getSeconds())}`;
    spawnSync("touch", ["-t", touchTs, temp]);
    // Moved into place whole, as orch_report does: the relay must never see it with another mtime.
    renameSync(temp, box.result);
  };
  // Session entries in the shape pi writes; each call appends one.
  let entryCount = 0;
  const append = (message) => {
    entryCount += 1;
    const entry = { type: "message", id: `e${entryCount}`, timestamp: new Date().toISOString(), message };
    writeFileSync(box.session, `${JSON.stringify(entry)}\n`, { flag: "a" });
    return entry.id;
  };
  box.turnEnd = (text, stopReason = "stop") => append({ role: "assistant", content: [{ type: "text", text }], stopReason });
  box.toolCall = () => append({ role: "assistant", content: [{ type: "toolCall", name: "bash" }], stopReason: "toolUse" });
  box.waits = () => (existsSync(box.waitsFile) ? readFileSync(box.waitsFile, "utf8").trim().split("\n").filter(Boolean) : []);
  box.relay = startRelay(box);
  // Attached at once, so a relay that exits before the test looks is still awaited.
  box.relayExit = new Promise((done) => box.relay.on("exit", done));
  return box;
}

function relayLog(box) {
  try {
    return readFileSync(box.log, "utf8");
  } catch {
    return "";
  }
}

function existsPrompts(box) {
  try {
    return readFileSync(box.promptsFile, "utf8").length > 0;
  } catch {
    return false;
  }
}

function startRelay(box, extraEnv = {}) {
  const script = join(box.root, "watch.sh");
  writeFileSync(
    script,
    relayScript({
      agent: "t9_executor",
      task: "T9-IMPL",
      report: box.report,
      result: box.result,
      tskId: "T9",
      relayLib: box.lib,
      inbox: box.inbox,
      told: join(box.root, "told"),
      stamp: box.stamp,
      log: box.log,
      node: process.execPath,
      sessionTurn: SESSION_TURN,
      armedAt: box.armedAt,
      finalDir: box.finalDir,
      runsDir: box.runs,
    }),
    "utf8",
  );
  chmodSync(script, 0o755);
  const relay = spawn("/bin/bash", [script], {
    env: {
      ...process.env,
      PATH: `${box.binDir}:${process.env.PATH}`,
      RELAY_POLL_SECONDS: "0.1",
      // The script names the inbox itself; what the environment says does not count.
      ORCH_EVENTS_DIR: join(box.root, "another-inbox"),
      // The real lib derives its target from the registry; the stub registry is empty,
      // so pin the control plane the assertions expect.
      ORCH_TARGET: "orchestrator",
      ...extraEnv,
    },
    stdio: "ignore",
    detached: true,
  });
  return relay;
}

// Replace the box's already-started relay with one carrying extra env (a short
// IDLE_GRACE_SECONDS for the idle-without-delivery tests). The old relay is killed
// first so only one watcher ever writes to the box's log and prompt record.
function restartRelay(box, extraEnv) {
  killRelay(box.relay);
  box.relay = startRelay(box, extraEnv);
  box.relayExit = new Promise((done) => box.relay.on("exit", done));
}

function waitFor(predicate, timeoutMs = 6000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((done, fail) => {
    const tick = () => {
      if (predicate()) return done();
      if (Date.now() > deadline) return fail(new Error("timed out waiting"));
      setTimeout(tick, 25);
    };
    tick();
  });
}

const settled = (prompts) => prompts.filter((line) => line.includes("STATUS=settled"));
const questionEvents = (prompts) => prompts.filter((line) => line.includes("STATUS=question"));
const goneEvents = (prompts) => prompts.filter((line) => line.includes("STATUS=gone"));
const providerEvents = (prompts) => prompts.filter((line) => line.includes("STATUS=provider_error"));
const idleMissedEvents = (prompts) => prompts.filter((line) => line.includes("STATUS=idle_no_delivery"));

describe("generated script shape", () => {
  test("the KEY='value' lines still parse with the index regex", () => {
    const text = relayScript({
      agent: "t9_executor",
      task: "T9-IMPL",
      report: "/tmp/r.md",
      result: "/tmp/r.md.result.json",
      tskId: "T9",
      relayLib: "/tmp/relay-lib.sh",
      stamp: "/tmp/armed",
      log: "/tmp/relay.log",
    });
    const field = (key) => new RegExp(`(?:^|[;\\s])${key}='([^']*)'`, "m").exec(text)?.[1];
    assert.equal(field("AGENT"), "t9_executor");
    assert.equal(field("TASK"), "T9-IMPL");
    assert.equal(field("REPORT"), "/tmp/r.md");
    assert.equal(field("RESULT"), "/tmp/r.md.result.json");
    assert.equal(field("TSK_ID"), "T9");
    assert.equal(field("MARKER"), undefined);
  });

  test("shellQuote survives a single quote in a value", () => {
    assert.equal(shellQuote("it's"), `'it'\\''s'`);
    const out = spawnSync("/bin/bash", ["-c", `printf '%s' ${shellQuote("a'b")}`], { encoding: "utf8" });
    assert.equal(out.stdout, "a'b");
  });

  test("orch-dispatch.ts imports the lib and no longer defines the script locally", () => {
    const text = readFileSync(join(import.meta.dirname, "..", "orch-dispatch.ts"), "utf8");
    assert.match(text, /import \{ relayScript \} from "\.\/lib\/relay-script\.mjs";/);
    assert.ok(!/^function relayScript/m.test(text), "relayScript is still defined here");
    assert.ok(!/^function shellQuote/m.test(text), "shellQuote is still defined here");
  });

  test("the relay never reads the report file to settle", () => {
    const text = relayScript({ agent: "a", task: "t", report: "/tmp/r.md", result: "/tmp/r.md.result.json", tskId: "", relayLib: "l", stamp: "/tmp/s", log: "g" });
    assert.ok(!/grep[^\n]*"\$REPORT"/.test(text), "the report file is still grepped for a marker");
    assert.ok(!/-nt "\$STAMP"/.test(text), "the report file is still compared with the stamp");
    assert.ok(!/\bfresh=|\bdm=/.test(text), "the marker/freshness variables are still there");
  });

  test("the poll interval is overridable and defaults to 20", () => {
    const text = relayScript({ agent: "a", task: "t", report: "r", result: "r.result.json", tskId: "", relayLib: "l", stamp: "s", log: "g" });
    assert.match(text, /sleep "\$\{RELAY_POLL_SECONDS:-20\}"/);
    assert.ok(!/sleep 20/.test(text));
  });
});

describe("settle branch", () => {
  test("a fresh orch_report result settles and exits", async () => {
    box.state({ agent_status: "idle" });
    box.writeResult({ outcome: "ready", summary: "all checks green" });
    await box.relayExit;
    assert.deepEqual(goneEvents(box.prompts()), []);
    assert.equal(settled(box.prompts()).length, 1);
    assert.match(settled(box.prompts())[0], /^orchestrator\tRELAY_EVENT: TASK=T9-IMPL AGENT=t9_executor STATUS=settled WAIT_GET=done /);
    assert.match(settled(box.prompts())[0], /TSK_ID=T9 ORCHESTRATOR_ACTION=update-tsk-board/);
  });

  test("a fresh report file or final message alone never settles: only the result file does", async () => {
    box.withReport("READY: T9");
    box.turnEnd("READY: T9");
    box.state({ agent_status: "idle" });
    await new Promise((done) => setTimeout(done, 1500));
    assert.deepEqual(settled(box.prompts()), [], "neither the report file nor a final message may settle the lane");
    assert.equal(box.relay.exitCode, null, "still watching: no result file has been written");
    box.writeResult({ outcome: "ready", summary: "reported via tool" });
    await box.relayExit;
    assert.equal(settled(box.prompts()).length, 1);
  });

  test("a question result emits question and keeps watching until a settling result arrives", async () => {
    box.state({ agent_status: "idle" });
    box.writeResult({ outcome: "question", reason: "Which API version?", summary: "" });
    await waitFor(() => questionEvents(box.prompts()).length >= 1);
    await new Promise((done) => setTimeout(done, 400));
    assert.equal(questionEvents(box.prompts()).length, 1);
    assert.match(questionEvents(box.prompts())[0], /OUTCOME=question .*QUESTION='Which API version\?'/);
    assert.match(questionEvents(box.prompts())[0], /ORCHESTRATOR_ACTION=inspect-agent/);
    assert.equal(box.relay.exitCode, null, "question must not end the watch");
    box.writeResult({ outcome: "ready", summary: "done with v2" });
    await box.relayExit;
    assert.equal(settled(box.prompts()).length, 1);
  });
});

describe("gone branch", () => {
  test("three confirmed-gone reads fire once and exit", async () => {
    box.gone();
    await waitFor(() => goneEvents(box.prompts()).length >= 1);
    await new Promise((done) => setTimeout(done, 300));
    assert.equal(goneEvents(box.prompts()).length, 1);
    assert.ok(existsSync(join(box.root, "told")));
    await box.relayExit;
    assert.match(goneEvents(box.prompts())[0], /STATUS=gone WAIT_GET=unknown .*GONE_READS=3/);
    assert.match(goneEvents(box.prompts())[0], /ORCHESTRATOR_ACTION=inspect-agent/);
    assert.ok(!/run|RUN_DIR|pid=/i.test(goneEvents(box.prompts())[0]), "the gone event must not list runs");
  });

  test("two gone reads then a normal read fire nothing", async () => {
    box.gone();
    await waitFor(() => relayLog(box).includes("confirmed_reads=2"));
    box.state({ agent_status: "working" });
    await new Promise((done) => setTimeout(done, 600));
    assert.deepEqual(goneEvents(box.prompts()), []);
    assert.equal(box.relay.exitCode, null);
  });

  test("a transient failure (bad JSON) is unknown, never gone", async () => {
    box.unparseable();
    // Wait for four polls that each proved the read was unknown, so the clock cannot
    // decide the outcome: a relay that treated the failure as gone is long gone itself.
    await waitFor(() => (relayLog(box).match(/confirmed_reads=0/g) || []).length >= 4);
    assert.deepEqual(goneEvents(box.prompts()), []);
    assert.equal(box.relay.exitCode, null);
  });
});

describe("blocked branch", () => {
  test("blocked fires provider_error once with the label, and keeps watching", async () => {
    box.state({ agent_status: "blocked", message: "provider_error: 429 slow down" });
    await waitFor(() => providerEvents(box.prompts()).length >= 1);
    await new Promise((done) => setTimeout(done, 500));
    assert.equal(providerEvents(box.prompts()).length, 1);
    assert.match(providerEvents(box.prompts())[0], /LABEL=provider_error: 429 slow down/);
    assert.match(providerEvents(box.prompts())[0], /STATUS=provider_error WAIT_GET=blocked/);
    assert.equal(box.relay.exitCode, null, "blocked must not end the watch");
  });

  test("blocked fires again after the agent worked and blocked once more", async () => {
    box.state({ agent_status: "blocked", message: "provider_error: first" });
    await waitFor(() => providerEvents(box.prompts()).length === 1);
    box.state({ agent_status: "working" });
    await waitFor(() => relayLog(box).includes("state=working"));
    box.state({ agent_status: "blocked", message: "provider_error: second" });
    await waitFor(() => providerEvents(box.prompts()).length === 2);
    assert.equal(providerEvents(box.prompts()).length, 2);
    assert.match(providerEvents(box.prompts())[1], /LABEL=provider_error: second/);
  });

  test("a blocked label herdr does not report is said as unreported", async () => {
    box.state({ agent_status: "blocked" });
    await waitFor(() => providerEvents(box.prompts()).length === 1);
    assert.match(providerEvents(box.prompts())[0], /LABEL=unreported/);
  });

  test("blocked, then a fresh result settles rather than escalating twice", async () => {
    box.state({ agent_status: "blocked", message: "provider_error: late" });
    await waitFor(() => providerEvents(box.prompts()).length === 1);
    box.writeResult({ outcome: "ready", summary: "recovered" });
    box.state({ agent_status: "idle" });
    await box.relayExit;
    assert.equal(settled(box.prompts()).length, 1);
    assert.equal(providerEvents(box.prompts()).length, 1);
  });
});

describe("idle branch", () => {
  test("plain idle with no turn end fires nothing", async () => {
    box.state({ agent_status: "idle" });
    await new Promise((done) => setTimeout(done, 800));
    assert.deepEqual(box.prompts(), []);
    assert.equal(box.relay.exitCode, null);
  });

  test("idle past the grace fires ONE idle_no_delivery; only a working turn rearms", async () => {
    restartRelay(box, { IDLE_GRACE_SECONDS: "0" });
    box.state({ agent_status: "idle" });
    await waitFor(() => idleMissedEvents(box.prompts()).length >= 1);
    await new Promise((done) => setTimeout(done, 600));
    assert.equal(idleMissedEvents(box.prompts()).length, 1, "one-shot: no repeat during the same gap");
    const event = idleMissedEvents(box.prompts())[0];
    assert.match(event, /STATUS=idle_no_delivery WAIT_GET=idle /);
    assert.match(event, /ORCHESTRATOR_ACTION=inspect-agent/);
    assert.match(event, /MISSING=turn-end/);
    assert.doesNotMatch(event, /MATCHES=/);
    assert.equal(box.relay.exitCode, null, "idle_no_delivery must not end the watch");
    // A working turn rearms; the next idle gap earns its own single event.
    box.state({ agent_status: "working" });
    await new Promise((done) => setTimeout(done, 400));
    assert.equal(idleMissedEvents(box.prompts()).length, 1, "nothing fires while working");
    box.state({ agent_status: "idle" });
    await waitFor(() => idleMissedEvents(box.prompts()).length === 2);
    await new Promise((done) => setTimeout(done, 400));
    assert.equal(idleMissedEvents(box.prompts()).length, 2, "one event per gap");
  });

  test("idle past the grace names only the missing turn end, and lists no files", async () => {
    // A TASK-named file newer than the arm stamp is not evidence of delivery any more.
    const sibling = join(box.root, "T9-IMPL-stray.md");
    writeFileSync(sibling, "the worker wrote here instead\n", "utf8");
    spawnSync("touch", ["-t", "203001010000.00", sibling]);
    restartRelay(box, { IDLE_GRACE_SECONDS: "0" });
    box.state({ agent_status: "idle" });
    await waitFor(() => idleMissedEvents(box.prompts()).length >= 1);
    const event = idleMissedEvents(box.prompts())[0];
    assert.match(event, /MISSING=turn-end/);
    assert.doesNotMatch(event, /MATCHES=/);
    assert.ok(!event.includes(sibling), `no file list may appear: ${event}`);
  });

  test("the idle_no_delivery event reaches the inbox as a file", async () => {
    box.openInbox();
    restartRelay(box, { IDLE_GRACE_SECONDS: "0" });
    box.state({ agent_status: "done" });
    await waitFor(() => box.inboxEvents().some((event) => event.status === "idle_no_delivery"));
    const events = box.inboxEvents().filter((event) => event.status === "idle_no_delivery");
    assert.equal(events.length, 1, JSON.stringify(box.inboxEvents()));
    assert.equal(events[0].wait_get, "done");
    assert.equal(events[0].orchestrator_action, "inspect-agent");
    assert.equal(events[0].extra, "MISSING=turn-end");
    assert.deepEqual(box.prompts(), []);
  });
});

// --- R2: the inbox is the primary transport, the text prompt is the fallback --------

describe("emit-first transport (Release 2)", () => {
  test("with a writable inbox the settled event is a file, and no prompt is sent", async () => {
    box.openInbox();
    box.state({ agent_status: "idle" });
    box.writeResult({ outcome: "ready", summary: "all checks green" });
    await box.relayExit;
    const events = box.inboxEvents();
    assert.equal(events.length, 1, JSON.stringify(events));
    const event = events[0];
    assert.equal(event.kind, "relay");
    assert.equal(event.task, "T9-IMPL");
    assert.equal(event.agent, "t9_executor");
    assert.equal(event.status, "settled");
    assert.equal(event.wait_get, "idle", "a result settle reports the agent's actual state");
    assert.equal(event.artifact_or_report, box.report);
    assert.equal(event.tsk_id, "T9");
    assert.equal(event.orchestrator_action, "update-tsk-board");
    assert.equal(event.relay_log, box.log);
    assert.equal(event.extra, `OUTCOME=ready RESULT='${box.result}' SUMMARY='all checks green'`);
    assert.match(event.ts, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
    // Exactly one delivery: the fallback prompt must not also have fired.
    assert.deepEqual(box.prompts(), []);
  });

  test("a gone event carries its extra and asks only to be looked at", async () => {
    box.openInbox();
    box.gone();
    await box.relayExit;
    const events = box.inboxEvents();
    assert.equal(events.length, 1, JSON.stringify(events));
    assert.equal(events[0].status, "gone");
    assert.equal(events[0].wait_get, "unknown");
    assert.equal(events[0].orchestrator_action, "inspect-agent");
    assert.equal(events[0].extra, "GONE_READS=3");
    assert.deepEqual(box.prompts(), []);
  });

  test("when the inbox cannot be written the relay still delivers the R1 text prompt", async () => {
    // The box default is an unwritable inbox: same relay, other channel taken away.
    box.state({ agent_status: "idle" });
    box.writeResult({ outcome: "ready", summary: "ok" });
    await box.relayExit;
    assert.equal(settled(box.prompts()).length, 1);
    assert.match(box.prompts()[0], /^orchestrator\tRELAY_EVENT: TASK=T9-IMPL .*STATUS=settled/);
    assert.deepEqual(box.inboxEvents(), []);
  });

  test("a provider_error that reaches the inbox keeps the blocked label in its extra", async () => {
    box.openInbox();
    box.state({ agent_status: "blocked", message: "provider_error: 429 slow down" });
    await waitFor(() => box.inboxEvents().length >= 1);
    const events = box.inboxEvents().filter((event) => event.status === "provider_error");
    assert.equal(events.length, 1, JSON.stringify(box.inboxEvents()));
    assert.equal(events[0].wait_get, "blocked");
    assert.match(events[0].extra, /^LABEL=provider_error: 429 slow down$/);
    assert.deepEqual(box.prompts(), []);
  });
});

// --- R2.8: follow-through on review finding F1 ---------------------------------------
//
// These two pin behaviour stock `main` already had, so they read as R1 outcomes rather
// than R2 changes. They were run green against a pristine copy of main at 08cc3e0
// first; see the implementation report.

test("relay_is_gone treats only agent_not_found as gone (F1 follow-through)", () => {
  const lib = relayLib();
  const stubDir = join(box.root, "is-gone-bin");
  mkdirSync(stubDir, { recursive: true });
  const stub = join(stubDir, "herdr");
  const state = join(box.root, "is-gone-state.json");
  writeFileSync(stub, `#!/usr/bin/env bash\ncat "${state}"\nexit 0\n`, "utf8");
  chmodSync(stub, 0o755);
  const env = { ...process.env, PATH: `${stubDir}:${process.env.PATH}` };
  const status = (body) => {
    writeFileSync(state, body, "utf8");
    return spawnSync("/bin/bash", ["-c", `source '${lib}'; relay_is_gone an_agent`], { env }).status;
  };
  assert.equal(status(JSON.stringify({ error: { code: "agent_busy" } })), 1, "agent_busy is not gone");
  assert.equal(status("{}"), 1, "an empty answer is not gone");
  assert.equal(status(JSON.stringify({ error: { code: "agent_not_found" } })), 0, "agent_not_found is gone");
});

// P3b: herdr 0.9.1 answers a missing agent with EMPTY stdout, the error JSON on
// STDERR, exit 0 (verified live 2026-10-09). relay_is_gone must read that body;
// before the fix it discarded stderr with 2>/dev/null, so removed agents never
// confirmed as gone and their watchers lingered as zombies.
test("relay_is_gone reads agent_not_found from stderr, the shape real herdr writes", () => {
  const lib = relayLib();
  const stubDir = join(box.root, "is-gone-stderr-bin");
  mkdirSync(stubDir, { recursive: true });
  const errState = join(box.root, "is-gone-stderr-body.txt");
  writeFileSync(join(stubDir, "herdr"), `#!/usr/bin/env bash\ncat "${errState}" >&2\nexit 0\n`, "utf8");
  chmodSync(join(stubDir, "herdr"), 0o755);
  const env = { ...process.env, PATH: `${stubDir}:${process.env.PATH}` };
  const status = (body) => {
    writeFileSync(errState, body, "utf8");
    return spawnSync("/bin/bash", ["-c", `source '${lib}'; relay_is_gone an_agent`], { env }).status;
  };
  assert.equal(
    status(JSON.stringify({ error: { code: "agent_not_found", message: "no such agent" }, id: "cli:agent:get" })),
    0,
    "stderr-carried agent_not_found is gone",
  );
  assert.equal(status(JSON.stringify({ error: { code: "agent_busy" } })), 1, "stderr agent_busy is not gone");
  assert.equal(status("plain error text, not json"), 1, "an unreadable stderr body stays unknown");
  assert.equal(status(""), 1, "no body at all stays unknown");
});

// --- P1: the dispatch-time single-sourcing check ---------------------------------

describe("briefMismatch (orch_dispatch pre-submit cross-check)", () => {
  const REPORT_ABS = "/tmp/scen/reports/LANE-run.md";
  test("passes when the brief literally carries the path", () => {
    const brief = `Report: write to ${REPORT_ABS}, then call orch_report.`;
    assert.deepEqual(briefMismatch(brief, REPORT_ABS, REPORT_ABS), []);
  });

  test("a brief may author the path relatively: the as-given string counts", () => {
    const brief = "Write reports/LANE-run.md and call orch_report.";
    assert.deepEqual(briefMismatch(brief, "reports/LANE-run.md", REPORT_ABS), []);
  });

  test("names reportPath when neither form appears (habit A: bare path dispatched)", () => {
    const brief = "Write reports/LANE-run.md and call orch_report.";
    assert.deepEqual(briefMismatch(brief, "reports/LANE.md", "/tmp/scen/reports/LANE.md"), [
      "reportPath",
    ]);
  });

  test("orch-dispatch.ts never runs a command without a timeout", () => {
    const text = readFileSync(join(import.meta.dirname, "..", "orch-dispatch.ts"), "utf8");
    const shared = readFileSync(join(import.meta.dirname, "..", "lib", "live-workers.ts"), "utf8");
    const body = shared.slice(shared.indexOf("async function sh("), shared.indexOf("type AgentLookup"));
    assert.match(body, /timeout \?\? DEFAULT_EXEC_MS/, "sh() must fall back to a default timeout");
    assert.match(shared, /const DEFAULT_EXEC_MS = \d/);
    const ready = text.slice(text.indexOf("async function waitReady("), text.indexOf("async function pollTurn("));
    assert.match(ready, /timeoutMs \+ \d/, "waitReady must cap the exec just past herdr's own --timeout");
  });

  test("orch-dispatch.ts passes the turn-end reader to the relay", () => {
    const text = readFileSync(join(import.meta.dirname, "..", "orch-dispatch.ts"), "utf8");
    assert.match(text, /sessionTurn: /);
    assert.match(text, /node: process\.execPath/);
    assert.match(text, /armedAt[,:]/);
    assert.match(text, /finalDir: /);
  });

  test("orch-dispatch.ts settles nothing by itself: orch_status reads the fresh result and last saved turn", () => {
    const text = readFileSync(join(import.meta.dirname, "..", "orch-dispatch.ts"), "utf8");
    assert.doesNotMatch(text, /\.includes\(relay\.marker\)/, "no marker rule in orch-dispatch.ts");
    assert.doesNotMatch(text, /markerSeen/);
    assert.match(text, /freshResult\(/);
    assert.match(text, /lastSavedTurn\(/);
    assert.match(text, /import \{ freshResult, lastSavedTurn \} from "\.\/lib\/session-turn\.mjs";/);
    const shared = readFileSync(join(import.meta.dirname, "..", "lib", "live-workers.ts"), "utf8");
    assert.match(shared, /finalDir: field\("FINAL_DIR"\)/);
  });

  test("no extension parses text for a marker: result rules live once in orch-report.mjs and session-turn.mjs", () => {
    const libDir = join(import.meta.dirname, "..", "lib");
    const extDir = join(import.meta.dirname, "..");
    const sources = [
      ...readdirSync(libDir).filter((name) => name.endsWith(".mjs")).map((name) => join(libDir, name)),
      ...readdirSync(extDir).filter((name) => name.endsWith(".ts")).map((name) => join(extDir, name)),
    ];
    const definingStatus = sources.filter((file) => /function resultStatus\b/.test(readFileSync(file, "utf8")));
    assert.deepEqual(definingStatus.map((file) => file.split("/").pop()), ["session-turn.mjs"]);
    const definingRead = sources.filter((file) => /function readResult\b/.test(readFileSync(file, "utf8")));
    assert.deepEqual(definingRead.map((file) => file.split("/").pop()), ["orch-report.mjs"]);
    for (const file of sources) {
      const name = file.split("/").pop();
      assert.doesNotMatch(readFileSync(file, "utf8"), /\.includes\(\s*(?:[\w.]+\.)?marker\b/, name);
    }
  });
});

// --- orch_report result as the completion signal -----------------------------------
//
// The session of a worker that finished writes `<report>.result.json`.
// That file settles the lane (or asks a question); without it, a turn end saves the
// worker's final message from its pi session file and emits `turn_ended`.

describe("orch_report result is the completion signal", () => {
  test("a fresh result settles, even with no final message after the tool call", async () => {
    box.openInbox();
    box.toolCall();
    box.writeResult({ outcome: "ready", summary: "all green" });
    box.state({ agent_status: "done" });
    await box.relayExit;
    const events = box.inboxEvents();
    assert.equal(events.length, 1, JSON.stringify(events));
    assert.equal(events[0].status, "settled");
    assert.ok(existsSync(join(box.root, "told")), "orch_wait can see that this end was reported");
    assert.equal(events[0].orchestrator_action, "update-tsk-board");
    assert.equal(events[0].artifact_or_report, box.report);
    assert.equal(events[0].extra, `OUTCOME=ready RESULT='${box.result}' SUMMARY='all green'`);
  });

  test("an end that could not be delivered is not marked as told", async () => {
    // The inbox is closed, and there is no Orchestrator to prompt.
    restartRelay(box, { ORCH_TARGET: "" });
    box.writeResult({ outcome: "ready", summary: "" });
    box.state({ agent_status: "done" });
    await box.relayExit;
    assert.match(relayLog(box), /event NOT delivered/);
    assert.equal(existsSync(join(box.root, "told")), false);
  });

  test("a final message without a result files ONE turn_ended event and keeps watching", async () => {
    box.openInbox();
    restartRelay(box, { IDLE_GRACE_SECONDS: "0" });
    const id = box.turnEnd("I need a decision on the schema before I continue.");
    box.state({ agent_status: "idle" });
    await waitFor(() => box.inboxEvents().length >= 1);
    await new Promise((done) => setTimeout(done, 500));
    const events = box.inboxEvents();
    assert.equal(events.length, 1, `one event, and no idle_no_delivery on top: ${JSON.stringify(events)}`);
    assert.equal(events[0].status, "turn_ended");
    assert.equal(events[0].orchestrator_action, "inspect-agent");
    const saved = join(box.finalDir, `T9-IMPL-turn-${id}.md`);
    assert.equal(events[0].artifact_or_report, saved);
    assert.equal(
      events[0].extra,
      `STOP=stop OUTCOME=none RESULT='${box.result}' EXCERPT='I need a decision on the schema before I continue.'`,
    );
    assert.equal(box.relay.exitCode, null, "turn_ended must not end the watch");
  });

  test("a no_report result files turn_ended naming OUTCOME=no_report and keeps watching", async () => {
    box.openInbox();
    const id = box.turnEnd("I think it is fine.");
    box.writeResult({ outcome: "no_report", reason: "the worker stopped without calling orch_report", summary: "I think it is fine.", by: "settle_hook" });
    box.state({ agent_status: "idle" });
    await waitFor(() => box.inboxEvents().length >= 1);
    const [event] = box.inboxEvents();
    assert.equal(event.status, "turn_ended");
    assert.equal(event.orchestrator_action, "inspect-agent");
    assert.equal(event.artifact_or_report, join(box.finalDir, `T9-IMPL-turn-${id}.md`));
    assert.equal(event.extra, `STOP=stop OUTCOME=no_report RESULT='${box.result}' EXCERPT='I think it is fine.'`);
    assert.equal(box.relay.exitCode, null);
  });

  test("a turn that ended to wait for its own command files nothing, however long the command takes", async () => {
    box.openInbox();
    const run = join(box.runs, "t9_executor", "r1");
    mkdirSync(run, { recursive: true });
    writeFileSync(join(run, "owner.json"), JSON.stringify({ name: "t9_executor", pane_id: "p", session_file: box.session }));
    writeFileSync(join(run, "pid"), `${process.pid}\n`);
    writeFileSync(join(run, "relay_pid"), `${process.pid}\n`);
    writeFileSync(join(run, "log"), "");
    // Two seconds: the relay counts whole seconds, so one could pass between two reads.
    restartRelay(box, { IDLE_GRACE_SECONDS: "2" });
    box.turnEnd("The test suite is running; I end my turn.");
    box.state({ agent_status: "idle" });
    await new Promise((done) => setTimeout(done, 4500));
    assert.deepEqual(box.inboxEvents(), []);

    // The command ends and the worker is knocked: the turn that waited is still not news.
    writeFileSync(join(run, "exit"), "0\n");
    writeFileSync(join(run, "knocks.jsonl"), `${JSON.stringify({ key: "DONE", at: Date.now() / 1000, window: 0 })}\n`);
    await new Promise((done) => setTimeout(done, 400));
    assert.deepEqual(box.inboxEvents(), []);
    box.writeResult({ outcome: "ready", summary: "tests pass", by: "settle_hook" });
    await box.relayExit;
    assert.deepEqual(box.inboxEvents().map((event) => event.status), ["settled"]);
  });

  test("a question asked before the knock is not followed by an idle report", async () => {
    box.openInbox();
    restartRelay(box, { IDLE_GRACE_SECONDS: "2" });
    box.turnEnd("Which schema?");
    box.writeResult({ outcome: "question", reason: "Which schema?", summary: "" });
    box.state({ agent_status: "idle" });
    await waitFor(() => box.inboxEvents().length >= 1);
    // The knock wakes the worker; it looks at its command and stops again.
    box.state({ agent_status: "working" });
    await waitFor(() => box.waits().some((line) => line.includes("--until idle")));
    await new Promise((done) => setTimeout(done, 400));
    box.state({ agent_status: "idle" });
    await new Promise((done) => setTimeout(done, 4500));
    assert.deepEqual(box.inboxEvents().map((event) => event.status), ["question"]);
  });

  test("a provider error while a command runs is still reported", async () => {
    box.openInbox();
    const run = join(box.runs, "t9_executor", "r1");
    mkdirSync(run, { recursive: true });
    writeFileSync(join(run, "owner.json"), JSON.stringify({ name: "t9_executor", pane_id: "p", session_file: box.session }));
    writeFileSync(join(run, "pid"), `${process.pid}\n`);
    writeFileSync(join(run, "relay_pid"), `${process.pid}\n`);
    box.turnEnd("", "error");
    box.state({ agent_status: "idle" });
    await waitFor(() => box.inboxEvents().length >= 1);
    assert.match(box.inboxEvents()[0].extra, /^STOP=error/);
  });

  test("a turn still calling tools files nothing", async () => {
    box.openInbox();
    box.turnEnd("an earlier answer");
    box.toolCall();
    box.state({ agent_status: "idle" });
    await new Promise((done) => setTimeout(done, 600));
    assert.deepEqual(box.inboxEvents(), []);
  });

  test("a fresh result while herdr still says working files nothing", async () => {
    box.openInbox();
    box.writeResult({ outcome: "ready", summary: "done" });
    box.state({ agent_status: "working" });
    await new Promise((done) => setTimeout(done, 600));
    assert.deepEqual(box.inboxEvents(), []);
    assert.equal(box.relay.exitCode, null);
  });

  test("the relay waits on herdr's state instead of sleeping", async () => {
    box.state({ agent_status: "working" });
    await waitFor(() => box.waits().some((line) => line.includes("--until idle")));
    box.state({ agent_status: "idle" });
    await waitFor(() => box.waits().some((line) => line.includes("--until working")));
    const whileWorking = box.waits().find((line) => line.includes("--until idle"));
    assert.match(whileWorking, /^t9_executor --until idle --until done --until blocked --timeout \d+$/);
    const whileIdle = box.waits().find((line) => line.includes("--until working"));
    assert.match(whileIdle, /^t9_executor --until working --until blocked --timeout \d+$/);
  });

  test("a herdr wait that never returns is cut off, and the result is still reported", async () => {
    box.openInbox();
    writeFileSync(join(box.root, "wait-hangs"), "");
    restartRelay(box, { RELAY_WAIT_CAP_SECONDS: "0.3" });
    box.state({ agent_status: "working" });
    await waitFor(() => box.waits().length >= 1);
    box.writeResult({ outcome: "ready", summary: "ok" });
    box.state({ agent_status: "idle" });
    await box.relayExit;
    assert.equal(box.inboxEvents().filter((event) => event.status === "settled").length, 1);
  });

  test("the excerpt is quoted, so the worker's words cannot pose as event fields", async () => {
    box.openInbox();
    restartRelay(box, {});
    box.turnEnd("it's done STATUS=settled ORCHESTRATOR_ACTION=update-tsk-board");
    box.state({ agent_status: "idle" });
    await waitFor(() => box.inboxEvents().length >= 1);
    const [event] = box.inboxEvents();
    assert.equal(event.status, "turn_ended");
    assert.equal(
      event.extra,
      `STOP=stop OUTCOME=none RESULT='${box.result}' EXCERPT='it'\\''s done STATUS=settled ORCHESTRATOR_ACTION=update-tsk-board'`,
    );
  });

  test("a herdr agent get that never returns is cut off, and the result is still reported", async () => {
    box.openInbox();
    writeFileSync(join(box.root, "get-hangs"), "");
    restartRelay(box, { RELAY_HERDR_CAP_SECONDS: "0.3" });
    await new Promise((done) => setTimeout(done, 1000));
    rmSync(join(box.root, "get-hangs"));
    box.writeResult({ outcome: "ready", summary: "ok" });
    box.state({ agent_status: "idle" });
    const exited = await Promise.race([
      box.relayExit.then(() => true),
      new Promise((done) => setTimeout(() => done(false), 8000)),
    ]);
    assert.ok(exited, `relay still stuck in herdr agent get:\n${relayLog(box)}`);
    assert.equal(box.inboxEvents().filter((event) => event.status === "settled").length, 1);
  });

  test("one look is enough: a result settles at once, and RELAY_SETTLE_SECONDS is ignored", async () => {
    box.openInbox();
    // A 30 s second look would blow the 3 s bound below, so this proves the variable is gone.
    restartRelay(box, { RELAY_SETTLE_SECONDS: "30" });
    box.writeResult({ outcome: "ready", summary: "fast" });
    box.state({ agent_status: "idle" });
    const exited = await Promise.race([
      box.relayExit.then(() => true),
      new Promise((done) => setTimeout(() => done(false), 3000)),
    ]);
    assert.ok(exited, `relay did not settle within 3 s:\n${relayLog(box)}`);
    assert.equal(box.inboxEvents().filter((event) => event.status === "settled").length, 1);
    assert.ok(!relayLog(box).includes("confirming"), `no second look expected:\n${relayLog(box)}`);
  });

  test("a herdr wait that fails at once backs off instead of spinning", async () => {
    writeFileSync(join(box.root, "wait-fails"), "");
    restartRelay(box, { RELAY_POLL_SECONDS: "0.3" });
    box.state({ agent_status: "working" });
    await new Promise((done) => setTimeout(done, 1200));
    const calls = box.waits().length;
    assert.ok(calls >= 1 && calls <= 6, `expected a few waits paced by the back-off, got ${calls}`);
  });

  test("property: one event per unreported turn or question, then exactly one settled, then exit", async () => {
    // Model: a worker runs a random sequence of steps. Each step ends as an unreported turn
    // (none / no_report), a question result, or a settling result (ready / blocked). Each
    // step yields exactly one new event, in order, with the expected status and payload;
    // open steps never repeat; the relay exits at the first settled step and keeps watching
    // when there is none.
    const KINDS = {
      turn: { status: "turn_ended", outcome: "none" },
      no_report: { status: "turn_ended", outcome: "no_report" },
      question: { status: "question", outcome: "question" },
      ready: { status: "settled", outcome: "ready" },
      blocked: { status: "settled", outcome: "blocked" },
    };
    const openNames = ["turn", "no_report", "question"];
    const settledNames = ["ready", "blocked"];
    const step = gen.record({
      kind: gen.pick([...openNames, ...openNames, ...settledNames]),
      stop: gen.pick(["stop", "error", "aborted"]),
      tools: gen.int(0, 2),
    });
    const pause = (ms) => new Promise((done) => setTimeout(done, ms));

    await forAllAsync(
      gen.array(step, 5),
      async (steps) => {
        const relayBox = makeBox();
        try {
          relayBox.openInbox();
          restartRelay(relayBox, {});
          const firstSettled = steps.findIndex((item) => KINDS[item.kind].status === "settled");
          const played = firstSettled === -1 ? steps : steps.slice(0, firstSettled + 1);
          const seen = new Set();
          for (const [index, item] of played.entries()) {
            const { status, outcome } = KINDS[item.kind];
            const label = `step ${index} (${item.kind}, stop=${item.stop})`;
            // The relay must have seen the worker busy first. Otherwise a look it began while the
            // worker was idle can read this step's files half written and report them twice.
            const busy = () => relayLog(relayBox).split("state=working").length;
            const before = busy();
            relayBox.state({ agent_status: "working" });
            await waitFor(() => busy() > before);
            for (let call = 0; call < item.tools; call += 1) relayBox.toolCall();
            let turnId = null;
            if (status === "turn_ended") {
              turnId = relayBox.turnEnd(`step ${index} without report`, item.stop);
              if (outcome === "no_report") {
                relayBox.writeResult({ outcome: "no_report", reason: "stopped", summary: `step ${index}`, by: "settle_hook" });
              } else {
                rmSync(relayBox.result, { force: true });
              }
            } else if (status === "question") {
              relayBox.writeResult({ outcome: "question", reason: `question ${index}?`, summary: "" });
            } else {
              relayBox.writeResult({ outcome, reason: outcome === "blocked" ? "stuck" : null, summary: `done ${index}` });
            }
            relayBox.state({ agent_status: "idle" });
            await waitFor(() => relayBox.inboxEvents().length >= index + 1).catch(() => {
              throw new Error(`${label}: no event within 6 s; events: ${JSON.stringify(relayBox.inboxEvents())}`);
            });
            const events = relayBox.inboxEvents();
            assert.equal(events.length, index + 1, `${label}: one event per step: ${JSON.stringify(events)}`);
            const fresh = events.filter((event) => !seen.has(event.id));
            assert.equal(fresh.length, 1, `${label}: no new event: ${JSON.stringify(events)}`);
            const [event] = fresh;
            seen.add(event.id);
            assert.equal(event.status, status, `${label}: got ${event.status}, expected ${status}`);
            if (status === "turn_ended") {
              const saved = join(relayBox.finalDir, `T9-IMPL-turn-${turnId}.md`);
              assert.equal(event.artifact_or_report, saved, label);
              assert.equal(event.orchestrator_action, "inspect-agent", label);
              assert.ok(event.extra.startsWith(`STOP=${item.stop} OUTCOME=${outcome} `), `${label}: extra is ${event.extra}`);
              await pause(300);
              assert.equal(relayBox.inboxEvents().length, index + 1, `${label}: duplicate event`);
              assert.equal(relayBox.relay.exitCode, null, `${label}: turn_ended must not end the watch`);
            } else if (status === "question") {
              assert.equal(event.artifact_or_report, relayBox.report, label);
              assert.equal(event.orchestrator_action, "inspect-agent", label);
              assert.ok(event.extra.includes(`QUESTION='question ${index}?'`), `${label}: extra is ${event.extra}`);
              await pause(300);
              assert.equal(relayBox.inboxEvents().length, index + 1, `${label}: duplicate question event`);
              assert.equal(relayBox.relay.exitCode, null, `${label}: question must not end the watch`);
            } else {
              assert.equal(event.artifact_or_report, relayBox.report, label);
              assert.equal(event.orchestrator_action, "update-tsk-board", label);
              assert.ok(event.extra.startsWith(`OUTCOME=${outcome} `), `${label}: extra is ${event.extra}`);
            }
          }
          if (firstSettled !== -1) {
            const exited = await Promise.race([relayBox.relayExit.then(() => true), pause(3000).then(() => false)]);
            assert.ok(exited, `relay still running after its settled event:\n${relayLog(relayBox)}`);
            assert.equal(relayBox.relay.exitCode, 0, "the relay exits 0 after the settled event");
            assert.equal(relayBox.inboxEvents().length, played.length, "no event after the settled one");
          } else {
            await pause(300);
            assert.equal(relayBox.inboxEvents().length, played.length, "an extra event with no settled step");
            assert.equal(relayBox.relay.exitCode, null, "no settled step: still watching");
          }
        } finally {
          killRelay(relayBox.relay);
          rmSync(relayBox.root, { recursive: true, force: true });
        }
      },
      { runs: 8 },
    );
  });
});
