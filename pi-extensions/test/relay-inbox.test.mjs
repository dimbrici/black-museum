// Tests for the relay inbox: claiming, ordering, dedupe, restart, the gate, and the
// exact pi calls a delivery makes.
//
// Real filesystem in per-test temp dirs. The production inbox is never touched, and no
// real Orchestrator session receives anything: delivery goes to a fake pi that records
// the option objects.

import assert from "node:assert/strict";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { jitiStaticPath, packageEntry } from "./jiti-path.mjs";
import { afterEach, beforeEach, describe, mock, test } from "node:test";

import { drainInbox, emitEvent, inboxPaths, startInboxWatch } from "../lib/orch-events.mjs";

let dir;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "relay-inbox-test-"));
  for (const sub of ["pending", "processed"]) mkdirSync(join(dir, sub), { recursive: true });
});
afterEach(() => {
  for (const sub of ["pending", "processed"]) {
    try {
      chmodSync(join(dir, sub), 0o755);
    } catch {}
  }
  rmSync(dir, { recursive: true, force: true });
});

/** Write an event straight into pending/, bypassing the emitter, for shape control. */
function file(name, body) {
  writeFileSync(join(dir, "pending", name), typeof body === "string" ? body : `${JSON.stringify(body)}\n`, "utf8");
  return name;
}

function event(task, status, extra = {}) {
  return {
    id: `${task}-${status}-id`,
    kind: "relay",
    task,
    agent: "t9_executor",
    status,
    wait_get: "unknown",
    artifact_or_report: "/tmp/r.md",
    tsk_id: "T9",
    orchestrator_action: status === "settled" ? "update-tsk-board" : "inspect-agent",
    relay_log: "/tmp/relay.log",
    ts: "2026-10-08T13:00:00Z",
    extra: "",
    ...extra,
  };
}

const listing = (sub) => {
  try {
    return readdirSync(join(dir, sub)).sort();
  } catch {
    return [];
  }
};

describe("drainInbox", () => {
  test("claims every pending event, oldest first, and moves it to processed/", () => {
    file("20260101T000000Z-aaaa-T1-settled.json", event("T1", "settled"));
    file("20260102T000000Z-bbbb-T2-gone.json", event("T2", "gone"));
    const seen = [];
    const out = drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    assert.deepEqual(seen, ["T1", "T2"], "delivered oldest first");
    assert.deepEqual(listing("pending"), []);
    assert.deepEqual(listing("processed"), ["20260101T000000Z-aaaa-T1-settled.json", "20260102T000000Z-bbbb-T2-gone.json"]);
    assert.equal(out.delivered.length, 2);
    assert.equal(out.claimed, 2);
  });

  test("I1: a second drain on the same dir delivers nothing (claim is the rename)", () => {
    file("20260101T000000Z-aaaa-T1-settled.json", event("T1", "settled"));
    const seen = [];
    drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    assert.deepEqual(seen, ["T1"], "an event was delivered more than once");
    assert.equal(listing("processed").length, 1);
  });

  test("restart durability: events written while nobody was watching are delivered at the next drain", () => {
    // The session was down: two senders filed events anyway.
    file("20260101T000000Z-aaaa-T1-gone.json", event("T1", "gone"));
    file("20260102T000000Z-bbbb-T2-gone.json", event("T2", "gone"));
    // A fresh session starts and drains: durability is the whole point.
    const seen = [];
    drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    assert.deepEqual(seen, ["T1", "T2"]);
    // And a restart after that delivery does not repeat it.
    const again = [];
    drainInbox({ inboxDir: dir, deliver: (e) => again.push(e.task) });
    assert.deepEqual(again, []);
  });

  test("R2.5: a malformed file is logged and skipped, and the good one still goes out", () => {
    file("20260101T000000Z-aaaa-bad.json", "{ this is not json");
    file("20260102T000000Z-bbbb-good.json", event("T2", "settled"));
    const logs = [];
    const seen = [];
    const out = drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task), log: (m) => logs.push(m) });
    assert.deepEqual(seen, ["T2"]);
    assert.equal(out.skipped, 1);
    assert.equal(logs.length, 1);
    assert.match(logs[0], /bad\.json: not json/);
    // It stays as evidence rather than being deleted or left to poison the queue.
    assert.equal(listing("pending").length, 0);
    assert.ok(listing("processed").includes("20260101T000000Z-aaaa-bad.json"));
  });

  test("a delivery that throws is logged, the rest continue, and it is not retried", () => {
    file("20260101T000000Z-aaaa-T1-settled.json", event("T1", "settled"));
    file("20260102T000000Z-bbbb-T2-settled.json", event("T2", "settled"));
    const seen = [];
    const logs = [];
    drainInbox({
      inboxDir: dir,
      log: (m) => logs.push(m),
      deliver: (e) => {
        seen.push(e.task);
        if (e.task === "T1") throw new Error("pi is not listening");
      },
    });
    assert.deepEqual(seen, ["T1", "T2"], "a failed delivery stalled the queue");
    assert.match(logs[0], /T1.*pi is not listening/);
    assert.deepEqual(listing("pending"), []);
  });

  test("temp names, dotfiles and non-json files are never claimed or delivered", () => {
    const real = file("20260101T000000Z-aaaa-T1-settled.json", event("T1", "settled"));
    file("20260101T000000Z-aaaa-T1-settled.json.tmp-abcd", event("T9", "settled"));
    file(".hidden.json", event("T8", "settled"));
    file("armed.stamp", "not json at all");
    const seen = [];
    drainInbox({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    assert.deepEqual(seen, ["T1"], "a temp or dot file was treated as an event");
    assert.ok(listing("pending").includes("armed.stamp"), "a non-event file was moved");
    assert.ok(listing("pending").includes(".hidden.json"));
    assert.deepEqual(listing("processed"), [real]);
  });

  test("an absent inbox is not a failure: there is simply nothing to deliver", () => {
    const missing = join(dir, "nothing", "here");
    const seen = [];
    const out = drainInbox({ inboxDir: missing, deliver: () => seen.push(1) });
    assert.deepEqual(seen, []);
    assert.equal(out.claimed, 0);
  });

  test("two drains racing on one file deliver it once, whoever wins the rename", () => {
    file("20260101T000000Z-aaaa-T1-settled.json", event("T1", "settled"));
    const seen = [];
    const deliver = (e) => seen.push(e.task);
    // Both read the same listing, then both try to claim: only one rename can succeed.
    const paths = inboxPaths(dir);
    const name = "20260101T000000Z-aaaa-T1-settled.json";
    const first = join(paths.pending, name);
    const second = join(paths.pending, name);
    const won = [];
    for (const from of [first, second]) {
      try {
        renameSync(from, join(paths.processed, name));
        won.push(from);
      } catch {
        // lost the race
      }
    }
    assert.equal(won.length, 1, "both claims succeeded");
    drainInbox({ inboxDir: dir, deliver });
    assert.deepEqual(seen, []);
  });
});

describe("startInboxWatch", () => {
  test("a new event file is delivered through the real fs.watch", async () => {
    const seen = [];
    const inbox = startInboxWatch({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    try {
      emitEvent({ task: "T7", agent: "t9_executor", status: "gone", artifact_or_report: "/tmp/r.md" }, { inboxDir: dir });
      await waitFor(() => seen.length > 0, 5000);
      assert.deepEqual(seen, ["T7"]);
      assert.equal(listing("pending").length, 0);
      assert.equal(listing("processed").length, 1);
    } finally {
      inbox.stop();
    }
  });

  test("the watcher does not deliver a mid-write temp file", async () => {
    const seen = [];
    const logs = [];
    const inbox = startInboxWatch({ inboxDir: dir, deliver: (e) => seen.push(e.task), log: (m) => logs.push(m) });
    try {
      // A temp name appears first; only the renamed file is an event.
      writeFileSync(join(dir, "pending", "20260101T000000Z-aaaa-T5-gone.json.tmp-beef"), "{ partial", "utf8");
      await new Promise((done) => setTimeout(done, 250));
      assert.deepEqual(seen, [], "a partial temp file was delivered");
      file("20260101T000000Z-aaaa-T6-gone.json", event("T6", "gone"));
      await waitFor(() => seen.length > 0, 5000);
      assert.deepEqual(seen, ["T6"]);
    } finally {
      inbox.stop();
    }
  });

  test("stop ends the watch: a later file waits for the next drain", async () => {
    const seen = [];
    const inbox = startInboxWatch({ inboxDir: dir, deliver: (e) => seen.push(e.task) });
    inbox.stop();
    file("20260101T000000Z-aaaa-T3-gone.json", event("T3", "gone"));
    await new Promise((done) => setTimeout(done, 300));
    assert.deepEqual(seen, []);
    assert.equal(listing("pending").length, 1, "a stopped watcher consumed the event");
  });

  test("drainNow delivers serially and oldest first for several files at once", async () => {
    file("20260101T000000Z-aaaa-T1-settled.json", event("T1", "settled"));
    file("20260101T000002Z-bbbb-T2-settled.json", event("T2", "settled"));
    const order = [];
    const inbox = startInboxWatch({ inboxDir: dir, deliver: (e) => order.push(e.task) });
    await inbox.drainNow();
    await inbox.drainNow();
    inbox.stop();
    assert.deepEqual(order, ["T1", "T2"], "overlapping or unordered delivery");
  });

  test("the watch creates the inbox directories on demand", () => {
    const fresh = join(dir, "deep", "new");
    const inbox = startInboxWatch({ inboxDir: fresh, deliver: () => {} });
    try {
      assert.ok(existsSync(join(fresh, "pending")));
      assert.ok(existsSync(join(fresh, "processed")));
    } finally {
      inbox.stop();
    }
  });
});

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

// --- the entry file: what a delivery calls, and who is allowed to deliver ----------

let box;

function fakePi(name) {
  const made = { name, sends: [], emits: [], handlers: {}, tools: {}, idle: true, pendingMessages: false };
  made.ctx = { isIdle: () => made.idle, hasPendingMessages: () => made.pendingMessages };
  made.pi = {
    getSessionName: () => made.name,
    on(event, handler) {
      const before = made.handlers[event];
      made.handlers[event] = async (...args) => {
        await before?.(...args);
        return handler(...args);
      };
    },
    sendMessage(message, options) {
      made.sends.push({ message, options });
    },
    registerTool(tool) {
      made.tools[tool.name] = tool;
    },
    events: { emit: (channel, data) => made.emits.push({ channel, data }) },
  };
  made.fire = async (event, data = {}) => {
    await made.handlers[event]?.(data, made.ctx);
  };
  made.wait = (signal) => made.tools.orch_wait.execute("call", {}, signal, undefined, made.ctx);
  // Every fake is registered for teardown: a failing assertion must not leave a real
  // fs.watch open, or the test process never exits.
  box.fakes.push(made);
  return made;
}

async function shutdownAll() {
  for (const fake of box.fakes) {
    try {
      await fake.handlers.session_shutdown?.({});
    } catch {}
  }
}

async function loadInto(fake, inbox) {
  const entry = join(import.meta.dirname, "..", "relay-inbox.ts");
  let factory = null;
  try {
    // Imported here so a machine without pi reports a load failure (UNVERIFIED)
    // instead of failing the whole file at import time.
    const jitiStatic = jitiStaticPath();
    const { createJiti } = await import(jitiStatic);
    // A bare checkout has no node_modules, so typebox comes from the pi install jiti is in.
    const typebox = join(dirname(jitiStatic), "..", "..", "typebox");
    const jiti = createJiti(import.meta.url, { moduleCache: false, alias: { typebox: packageEntry(typebox) } });
    factory = await jiti.import(entry, { default: true });
  } catch (cause) {
    return { loaded: false, reason: cause.message };
  }
  const saved = { ...process.env };
  process.env.ORCH_EVENTS_DIR = inbox;
  delete process.env.HERDR_PANE_ID;
  box.restore = () => {
    for (const key of Object.keys(process.env)) if (!(key in saved)) delete process.env[key];
    Object.assign(process.env, saved);
  };
  let error = null;
  try {
    await factory(fake.pi);
  } catch (cause) {
    error = cause;
  }
  return { loaded: true, error };
}

/** Load the entry with this test's temp inbox and a chosen session name. */
async function loadInbox(name = box.sessionName) {
  const fake = fakePi(name);
  const loaded = await loadInto(fake, box.inbox);
  return { ...loaded, fake };
}

beforeEach(() => {
  box = { root: mkdtempSync(join(tmpdir(), "relay-inbox-entry-")), inbox: "", sessionName: "orchestrator", fakes: [] };
  box.inbox = join(box.root, "inbox");
});
afterEach(async () => {
  await shutdownAll();
  box.restore?.();
  rmSync(box.root, { recursive: true, force: true });
});

describe("relay-inbox.ts (the entry)", () => {
  test("a delivery is a relay-event message with triggerTurn and followUp, plus a bus emit", async () => {
    const loaded = await loadInbox();
    if (!loaded.loaded) return console.log(`  [inbox smoke] UNVERIFIED: ${loaded.reason}`);
    if (loaded.error) throw loaded.error;
    emitEvent({ task: "T9-IMPL", agent: "t9_executor", status: "settled", wait_get: "done", artifact_or_report: "/tmp/r.md", tsk_id: "T9" }, { inboxDir: box.inbox });
    await loaded.fake.fire("session_start");
    assert.equal(loaded.fake.sends.length, 1);
    const { message, options } = loaded.fake.sends[0];
    assert.equal(message.customType, "relay-event");
    assert.equal(message.display, true);
    assert.equal(message.details.event.status, "settled");
    // The flat line keeps R1\'s field order, RELAY_LOG last of the named fields.
    assert.match(message.content, /^RELAY_EVENT: TASK=T9-IMPL AGENT=t9_executor STATUS=settled/);
    assert.match(message.content, / ORCHESTRATOR_ACTION=update-tsk-board RELAY_LOG=/);
    assert.equal(options.triggerTurn, true, "an idle Orchestrator must be woken");
    assert.equal(options.deliverAs, "followUp", "a busy Orchestrator must not be steered");
    assert.equal(loaded.fake.emits.length, 1);
    assert.equal(loaded.fake.emits[0].channel, "relay:event");
    assert.equal(loaded.fake.emits[0].data.task, "T9-IMPL");
  });

  test("I2: a worker session delivers nothing and emits nothing", async () => {
    const loaded = await loadInbox("t9_executor");
    if (!loaded.loaded) return console.log(`  [inbox smoke] UNVERIFIED: ${loaded.reason}`);
    if (loaded.error) throw loaded.error;
    emitEvent({ task: "T9-IMPL", agent: "x", status: "settled" }, { inboxDir: box.inbox });
    await loaded.fake.fire("session_start");
    await new Promise((done) => setTimeout(done, 200));
    assert.deepEqual(loaded.fake.sends, [], "a worker session delivered an event");
    assert.deepEqual(loaded.fake.emits, [], "a worker session emitted on the bus");
    // The event is untouched: it stays for the Orchestrator to claim.
    assert.equal(readdirSync(join(box.inbox, "pending")).length, 1);
  });

  test("an unresolvable identity is inert, not a guesser", async () => {
    // Set the name on the box rather than passing undefined: an explicit undefined
    // would be swallowed by loadInbox's default parameter.
    box.sessionName = undefined;
    const loaded = await loadInbox();
    if (!loaded.loaded) return console.log(`  [inbox smoke] UNVERIFIED: ${loaded.reason}`);
    if (loaded.error) throw loaded.error;
    emitEvent({ task: "T9-IMPL", agent: "x", status: "settled" }, { inboxDir: box.inbox });
    await loaded.fake.fire("session_start");
    await new Promise((done) => setTimeout(done, 200));
    assert.deepEqual(loaded.fake.sends, []);
    assert.deepEqual(loaded.fake.emits, []);
    assert.equal(readdirSync(join(box.inbox, "pending")).length, 1);
  });

  test("a suffixed orchestrator name is still the Orchestrator, and a lookalike is not", async () => {
    for (const [name, expectDelivery] of [
      ["orchestrator", true],
      ["orchestrator-2", true],
      ["Orchestrator", true],
      ["orchestratorator", false],
      ["not-orchestrator", false],
      ["orch_something", false],
      ["t9_executor", false],
    ]) {
      const root = mkdtempSync(join(tmpdir(), "gate-"));
      const inbox = join(root, "inbox");
      const fake = fakePi(name);
      try {
        const loaded = await loadInto(fake, inbox);
        if (!loaded.loaded) return console.log(`  [gate smoke] UNVERIFIED: ${loaded.reason}`);
        if (loaded.error) throw loaded.error;
        emitEvent({ task: "T", agent: "x", status: "gone" }, { inboxDir: inbox });
        await fake.fire("session_start");
        await new Promise((done) => setTimeout(done, 150));
        assert.equal(fake.sends.length > 0, expectDelivery, `identity ${name}`);
      } finally {
        await fake.handlers.session_shutdown?.({});
        box.restore?.();
        rmSync(root, { recursive: true, force: true });
      }
    }
  });

  test("shutdown stops the watcher but leaves the inbox and its files as evidence", async () => {
    const loaded = await loadInbox();
    if (!loaded.loaded) return console.log(`  [inbox smoke] UNVERIFIED: ${loaded.reason}`);
    if (loaded.error) throw loaded.error;
    await loaded.fake.fire("session_start");
    await loaded.fake.fire("session_shutdown");
    emitEvent({ task: "T5", agent: "x", status: "gone" }, { inboxDir: box.inbox });
    await new Promise((done) => setTimeout(done, 300));
    assert.deepEqual(loaded.fake.sends, [], "a shut-down watcher kept delivering");
    assert.ok(existsSync(join(box.inbox, "pending")), "shutdown deleted the inbox");
    assert.equal(readdirSync(join(box.inbox, "pending")).length, 1);
  });

  test("the watchdog's tool_hung event is delivered like any other", async () => {
    const loaded = await loadInbox();
    if (!loaded.loaded) return console.log(`  [inbox smoke] UNVERIFIED: ${loaded.reason}`);
    if (loaded.error) throw loaded.error;
    emitEvent(
      {
        task: "tool_hung",
        agent: "t9_executor",
        status: "tool_hung",
        extra: "TOOL=bash SILENT_SECONDS=600 TOTAL_SECONDS=600 PANE=pane-1",
        tool: { toolCallId: "c", toolName: "bash", argsPreview: "sleep 999", silentSeconds: 600, totalSeconds: 600 },
      },
      { inboxDir: box.inbox },
    );
    await loaded.fake.fire("session_start");
    assert.equal(loaded.fake.sends.length, 1);
    assert.match(loaded.fake.sends[0].message.content, /STATUS=tool_hung/);
    assert.match(loaded.fake.sends[0].message.content, /ORCHESTRATOR_ACTION=inspect-agent/);
    assert.match(loaded.fake.sends[0].message.content, /SILENT_SECONDS=600/);
    assert.equal(loaded.fake.sends[0].message.details.event.tool.toolName, "bash");
  });
});

describe("orch_wait", () => {
  const settled = (task) => emitEvent({ task, agent: "t9_executor", status: "settled" }, { inboxDir: box.inbox });

  /** A started Orchestrator session in the middle of a turn, as it is when a tool runs. */
  async function midTurn(t, name) {
    const loaded = await loadInbox(name);
    if (!loaded.loaded) {
      t.skip(`UNVERIFIED: ${loaded.reason}`);
      return null;
    }
    if (loaded.error) throw loaded.error;
    await loaded.fake.fire("session_start");
    loaded.fake.idle = false;
    return loaded.fake;
  }

  test("a worker event ends the wait and is its result, not a second message", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const waiting = fake.wait();
    settled("T1");
    const result = await waiting;
    assert.match(result.content[0].text, /^RELAY_EVENT: TASK=T1 AGENT=t9_executor STATUS=settled/);
    assert.equal(result.details.events[0].task, "T1");
    await fake.fire("agent_settled", { aborted: false });
    assert.deepEqual(fake.sends, [], "the event was delivered twice");
  });

  test("events that arrived earlier in the turn end the wait at once, all of them", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    settled("T1");
    settled("T2");
    await waitFor(() => fake.emits.length === 2);
    assert.deepEqual(fake.sends, [], "a busy session is not sent an event it may wait for");
    const result = await fake.wait();
    assert.deepEqual(result.details.events.map((e) => e.task).sort(), ["T1", "T2"]);
  });

  test("an event nobody waits for is delivered as a follow-up when the turn would end", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    settled("T1");
    await waitFor(() => fake.emits.length === 1);
    await fake.fire("turn_end", { message: { stopReason: "toolUse" }, toolResults: [{}] });
    assert.deepEqual(fake.sends, [], "sent while the model still works");
    await fake.fire("turn_end", { message: { stopReason: "stop" }, toolResults: [] });
    assert.deepEqual(fake.sends.map((s) => s.options), [{ triggerTurn: true, deliverAs: "followUp" }]);
    await fake.fire("agent_settled", { aborted: false });
    assert.equal(fake.sends.length, 1, "delivered twice");
  });

  // Both would put the event in pi's follow-up queue while the run goes on, where a later
  // orch_wait cannot see it and would wait for an event that already came.
  for (const [why, stopReason, pendingMessages] of [
    ["a failed model reply that pi retries", "error", false],
    ["a human message that keeps the run going", "stop", true],
  ]) {
    test(`${why} does not take a held event away from orch_wait`, async (t) => {
      const fake = await midTurn(t);
      if (!fake) return;
      settled("T1");
      await waitFor(() => fake.emits.length === 1);
      fake.pendingMessages = pendingMessages;
      await fake.fire("turn_end", { message: { stopReason }, toolResults: [] });
      assert.deepEqual(fake.sends, []);
      assert.equal((await fake.wait()).details.events[0].task, "T1");
    });
  }

  test("an event held when the human aborts is shown without starting a new turn", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    settled("T1");
    await waitFor(() => fake.emits.length === 1);
    await fake.fire("turn_end", { message: { stopReason: "aborted" }, toolResults: [] });
    await fake.fire("agent_settled", { aborted: true });
    assert.equal(fake.sends.length, 1);
    assert.equal(fake.sends[0].options.triggerTurn, false);
  });

  test("a message from the human ends the wait and the turn, so the message is read next", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const waiting = fake.wait();
    fake.pendingMessages = true;
    const result = await waiting;
    assert.equal(result.terminate, true);
    assert.match(result.content[0].text, /human/);
  });

  /**
   * One worker as orch_dispatch leaves it, with herdr's answer about it. `told` is what the relay
   * leaves behind once it has reported the end. `others` are more workers by name.
   */
  function worker(fake, { status = "working", relayRuns = true, result, session = "", herdr, told = false, others = {} } = {}) {
    process.env.ORCH_HOME = join(box.root, "home");
    fake.ctx.cwd = box.root;
    const relay = join(box.root, "home", "relay");
    mkdirSync(relay, { recursive: true });
    const resultPath = join(box.root, "T9.md.result.json");
    if (result) writeFileSync(resultPath, JSON.stringify(result));
    writeFileSync(join(relay, "T9-watch.sh"), `AGENT='t9_executor'\nTASK='T9'\nRESULT='${resultPath}'\nARMED_AT='1'\nTOLD='${join(relay, "T9.told")}'\n`);
    if (told) writeFileSync(join(relay, "T9.told"), "");
    for (const name of Object.keys(others)) writeFileSync(join(relay, `${name}-watch.sh`), `AGENT='${name}'\nTASK='${name}'\nARMED_AT='1'\n`);
    const now = { status, relayRuns, herdr };
    fake.pi.exec = async (cmd, args) => {
      const other = Object.keys(others).find((name) => args.at(-1).includes(name));
      if (cmd === "pgrep") return other || now.relayRuns ? { code: 0, stdout: "42\n" } : { code: 1, stdout: "" };
      if (other) return { code: 0, stdout: JSON.stringify({ result: { agent: { agent_status: others[other] } } }) };
      if (now.herdr) return now.herdr;
      return { code: 0, stdout: JSON.stringify({ result: { agent: { agent_status: now.status, agent_session: { value: session } } } }) };
    };
    return now;
  }

  /** Waits, lets `minutes` pass, and says what the wait returned; null when it still waits. */
  async function afterMinutes(fake, minutes) {
    mock.timers.enable({ apis: ["setInterval", "Date"], now: Date.now() });
    try {
      let result = null;
      const abort = new AbortController();
      const waiting = fake.wait(abort.signal).then((value) => (result = value), () => {});
      for (let i = 0; i < minutes; i += 1) {
        mock.timers.tick(60_000);
        await new Promise((done) => setImmediate(done));
      }
      abort.abort();
      await waiting;
      return result && result.content[0].text;
    } finally {
      mock.timers.reset();
    }
  }

  test("while the workers work normally it goes on waiting, however long", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    worker(fake);
    assert.equal(await afterMinutes(fake, 65), null);
  });

  for (const [what, how, says] of [
    ["is idle without a result", { status: "idle" }, /t9_executor is idle and has not reported/],
    ["is blocked", { status: "blocked" }, /t9_executor is blocked/],
    ["still waits for an answer", { status: "idle", result: { kind: "implementation", outcome: "question", reason: "Which schema?" } }, /waits for your answer: Which schema\?/],
    ["stopped without finishing", { status: "idle", result: { kind: "review", outcome: "no_report", reason: "no verdict" } }, /stopped without finishing: no verdict/],
    ["works but its relay has stopped", { relayRuns: false }, /its relay has stopped/],
    ["cannot be read", { herdr: { code: 1, stderr: "socket closed" } }, /herdr did not say how it is.*socket closed/],
    ["left while its relay was gone", { relayRuns: false, herdr: { code: 1, stderr: JSON.stringify({ error: { code: "agent_not_found" } }) } }, /t9_executor is gone, but its relay stopped before it said so/],
    ["handed in while its relay was gone", { status: "idle", relayRuns: false, result: { kind: "implementation", outcome: "ready" } }, /t9_executor has handed in \(ready\), but its relay stopped before it said so/],
    ["handed in while its relay was gone and herdr does not answer", { relayRuns: false, herdr: { code: 1, stderr: "socket closed" }, result: { kind: "implementation", outcome: "ready" } }, /t9_executor has handed in \(ready\)/],
    ["was finished with before herdr stopped answering", { told: true, relayRuns: false, herdr: { code: 1, stderr: "socket closed" } }, /found:\nNo worker is at work/],
    ["was prompted again after it handed in", { told: true, relayRuns: false, result: { kind: "implementation", outcome: "ready" } }, /t9_executor is working, but its relay has stopped/],
    ["has left", { told: true, relayRuns: false, herdr: { code: 1, stderr: JSON.stringify({ error: { code: "agent_not_found" } }) } }, /No worker is at work/],
    ["has handed in", { told: true, relayRuns: false, status: "idle", result: { kind: "implementation", outcome: "ready" } }, /No worker is at work/],
  ]) {
    test(`a worker that ${what} ends the wait at the next check, with what was found`, async (t) => {
      const fake = await midTurn(t);
      if (!fake) return;
      worker(fake, how);
      assert.equal(await afterMinutes(fake, 9), null, "nothing is looked at before 10 minutes");
      assert.match(await afterMinutes(fake, 11), says);
    });
  }

  test("what was found once is not reported again while another worker is at work", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const now = worker(fake, { status: "idle", result: { kind: "implementation", outcome: "question", reason: "Which schema?" }, others: { t8_executor: "working" } });
    assert.match(await afterMinutes(fake, 11), /Which schema\?/);
    assert.equal(await afterMinutes(fake, 65), null, "the Orchestrator already knows");
    now.status = "blocked";
    assert.match(await afterMinutes(fake, 11), /is blocked/, "something else is news");
    now.status = "working";
    assert.equal(await afterMinutes(fake, 11), null);
    now.status = "blocked";
    assert.match(await afterMinutes(fake, 11), /is blocked/, "the same again after it worked is news too");
  });

  test("when only known cases are left, the wait says that no event will come", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    worker(fake, { status: "idle" });
    await afterMinutes(fake, 11);
    assert.match(await afterMinutes(fake, 11), /has not reported\n.*No other worker is at work/);
  });

  test("an old relay script does not hide the worker that has the name now", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    worker(fake, { status: "blocked" });
    const relay = join(box.root, "home", "relay");
    const old = join(box.root, "old.json");
    writeFileSync(old, JSON.stringify({ kind: "implementation", outcome: "ready" }));
    writeFileSync(join(relay, "T9-watch.sh"), readFileSync(join(relay, "T9-watch.sh"), "utf8").replace("ARMED_AT='1'", "ARMED_AT='2'"));
    writeFileSync(join(relay, "T9A-watch.sh"), `AGENT='t9_executor'\nTASK='T9A'\nRESULT='${old}'\nARMED_AT='1'\n`);
    assert.match(await afterMinutes(fake, 11), /t9_executor is blocked/);
  });

  test("a quote in the folder's name does not cut the paths of a worker", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    worker(fake, { status: "idle", relayRuns: false });
    const result = join(box.root, "O'Brien.json");
    writeFileSync(result, JSON.stringify({ kind: "implementation", outcome: "ready" }));
    const quoted = result.replaceAll("'", "'\\''");
    writeFileSync(join(box.root, "home", "relay", "T9-watch.sh"), `AGENT='t9_executor'\nRESULT='${quoted}'\nARMED_AT='1'\nTOLD='/nowhere'\n`);
    assert.match(await afterMinutes(fake, 11), /has handed in \(ready\)/);
  });

  test("a worker that says it works but wrote nothing for half an hour is stuck", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const session = join(box.root, "session.jsonl");
    writeFileSync(session, "{}\n");
    worker(fake, { session });
    assert.equal(await afterMinutes(fake, 25), null);
    assert.match(await afterMinutes(fake, 45), /its session has not changed for 3\d minutes/);
  });

  test("an idle worker whose own command still runs is working normally", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const session = join(box.root, "session.jsonl");
    worker(fake, { status: "idle", session });
    const run = join(box.root, "home", "runs", "run-command", "t9_executor", "r1");
    mkdirSync(run, { recursive: true });
    writeFileSync(join(run, "owner.json"), JSON.stringify({ session_file: session }));
    writeFileSync(join(run, "pid"), `${process.pid}\n`);
    writeFileSync(join(run, "relay_pid"), `${process.pid}\n`);
    assert.equal(await afterMinutes(fake, 25), null);
  });

  test("the human ends the wait at once, also while a check is running", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    worker(fake);
    fake.pi.exec = () => new Promise(() => {}); // herdr hangs
    mock.timers.enable({ apis: ["setInterval", "Date"], now: Date.now() });
    try {
      const waiting = fake.wait();
      mock.timers.tick(11 * 60_000);
      fake.pendingMessages = true;
      mock.timers.tick(1_000);
      assert.equal((await waiting).terminate, true);
    } finally {
      mock.timers.reset();
    }
  });

  test("what a check found after the wait had ended is said by the next wait", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    worker(fake, { status: "blocked", others: { t8_executor: "working" } });
    const exec = fake.pi.exec;
    let answer;
    fake.pi.exec = async (...args) => {
      await new Promise((done) => (answer = done));
      return exec(...args);
    };
    mock.timers.enable({ apis: ["setInterval", "Date"], now: Date.now() });
    const waiting = fake.wait();
    mock.timers.tick(11 * 60_000);
    fake.pendingMessages = true;
    mock.timers.tick(1_000);
    await waiting;
    mock.timers.reset();
    fake.pendingMessages = false;
    fake.pi.exec = exec;
    answer();
    await new Promise((done) => setTimeout(done, 20));
    assert.match(await afterMinutes(fake, 11), /is blocked/);
  });

  test("an aborted wait ends, and a later event is not lost to it", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const abort = new AbortController();
    const waiting = fake.wait(abort.signal);
    abort.abort();
    await assert.rejects(waiting, /aborted/);
    settled("T1");
    const result = await fake.wait();
    assert.equal(result.details.events[0].task, "T1");
  });

  test("a second wait at the same time is refused, and the first still gets the event", async (t) => {
    const fake = await midTurn(t);
    if (!fake) return;
    const waiting = fake.wait();
    await assert.rejects(fake.wait(), /already waiting/);
    settled("T1");
    assert.equal((await waiting).details.events.length, 1);
  });

  test("a worker session does not get the tool", async (t) => {
    const fake = await midTurn(t, "t9_executor");
    if (!fake) return;
    assert.deepEqual(fake.tools, {});
  });
});
