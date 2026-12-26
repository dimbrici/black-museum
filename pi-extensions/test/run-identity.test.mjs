// Tests for lib/run-identity.mjs: the one answer to "which session is this, and is it the
// Orchestrator?" that the guard, the rulebook, the orch_* tools and the inbox share.

import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";

import { isOrchestrator, isOrchestratorName, sessionIdentity, whenOrchestrator } from "../lib/run-identity.mjs";

let dir;
let env;
const session = (name) => ({ getSessionName: () => name });

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "run-identity-"));
  const agents = JSON.stringify({ result: { agents: [{ pane_id: "p1", name: "orchestrator-alpha" }] } });
  writeFileSync(join(dir, "herdr"), `#!/bin/sh\necho '${agents}'\n`, { mode: 0o755 });
  env = { PATH: process.env.PATH, RUN_RELAY_HERDR_BIN: join(dir, "herdr"), HERDR_PANE_ID: "p1" };
});
afterEach(() => rmSync(dir, { recursive: true, force: true }));

test("only a whole orchestrator name counts, in any case", () => {
  for (const name of ["orchestrator", "orchestrator-alpha", "Orchestrator"]) assert.ok(isOrchestratorName(name), name);
  for (const name of ["orch", "worker-not-orch", "orch_discuss", "extensibility-orchestrator", "orchestrator_x", "", null, undefined]) {
    assert.equal(isOrchestratorName(name), false, String(name));
  }
});

describe("sessionIdentity", () => {
  test("pi's own name comes first", () => {
    assert.deepEqual(sessionIdentity(session(" t1_executor "), env), { name: "t1_executor", source: "pi session name" });
    assert.equal(isOrchestrator(session("t1_executor"), env), false);
  });

  test("a session without a name is the herdr agent in its pane", () => {
    const throws = { getSessionName: () => { throw new Error("no session"); } };
    for (const pi of [session(undefined), session("  "), throws]) {
      assert.deepEqual(sessionIdentity(pi, env), { name: "orchestrator-alpha", source: "herdr agent in pane p1" });
      assert.equal(isOrchestrator(pi, env), true);
    }
  });

  test("nobody knows the name: null, and not the orchestrator", () => {
    for (const unknown of [{ ...env, HERDR_PANE_ID: "" }, { ...env, HERDR_PANE_ID: "p2" }, { ...env, RUN_RELAY_HERDR_BIN: join(dir, "gone") }]) {
      assert.deepEqual(sessionIdentity(session(undefined), unknown), { name: null, source: "unresolved" });
      assert.equal(isOrchestrator(session(undefined), unknown), false);
    }
  });
});

describe("whenOrchestrator", () => {
  function fakeSession(name) {
    const handlers = {};
    const made = { name, started: 0 };
    made.pi = { getSessionName: () => made.name, on: (event, handler) => (handlers[event] = handler) };
    made.fire = (event) => handlers[event]?.({}, {});
    whenOrchestrator(made.pi, () => (made.started += 1), env);
    return made;
  }

  test("starts once in the Orchestrator's session, and again after the session was replaced", async () => {
    const made = fakeSession("orchestrator");
    for (const event of ["session_start", "before_agent_start", "before_agent_start"]) await made.fire(event);
    assert.equal(made.started, 1);
    await made.fire("session_shutdown");
    await made.fire("session_start");
    assert.equal(made.started, 2);
  });

  test("never in a worker's session, but in one that becomes the Orchestrator later", async () => {
    const made = fakeSession("t1_executor");
    for (const event of ["session_start", "before_agent_start"]) await made.fire(event);
    assert.equal(made.started, 0);
    made.name = "orchestrator";
    await made.fire("before_agent_start");
    assert.equal(made.started, 1);
  });
});
