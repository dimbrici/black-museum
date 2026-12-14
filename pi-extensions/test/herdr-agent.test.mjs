// Tests for lib/herdr-agent.mjs: what one `herdr agent get` answer means.
//
// Only herdr's own agent_not_found answer means the agent is absent. A timeout, a
// socket error or unreadable output means "unknown": treating it as absent would let
// orch_dispatch replace a live worker and orch_stop report a live worker as gone.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, test } from "node:test";

import { readAgentGet } from "../lib/herdr-agent.mjs";
import { forAll, gen, TEXT_ALPHABET } from "./property.mjs";

const NOT_FOUND = '{"error":{"code":"agent_not_found","message":"agent target x not found"},"id":"cli:agent:get"}';
const AGENT = { name: "t9_executor", agent_status: "idle", pane_id: "p1" };

describe("readAgentGet", () => {
  test("a registry answer is the agent", () => {
    const result = readAgentGet({ code: 0, stdout: JSON.stringify({ result: { agent: AGENT } }), stderr: "" });
    assert.deepEqual(result, { state: "found", agent: AGENT });
  });

  test("herdr's agent_not_found on stderr means absent", () => {
    assert.deepEqual(readAgentGet({ code: 1, stdout: "", stderr: NOT_FOUND }), { state: "absent" });
  });

  test("herdr's agent_not_found on stdout means absent too", () => {
    assert.deepEqual(readAgentGet({ code: 1, stdout: NOT_FOUND, stderr: "" }), { state: "absent" });
  });

  test("a command killed at its timeout is unknown, not absent", () => {
    const result = readAgentGet({ code: 143, stdout: "", stderr: "" });
    assert.equal(result.state, "unknown");
    assert.match(result.detail, /143/);
  });

  test("a socket error is unknown", () => {
    const result = readAgentGet({ code: 1, stdout: "", stderr: "error: could not connect to herdr socket" });
    assert.equal(result.state, "unknown");
    assert.match(result.detail, /socket/);
  });

  test("exit 0 with output that is not an agent is unknown", () => {
    assert.equal(readAgentGet({ code: 0, stdout: "not json", stderr: "" }).state, "unknown");
    assert.equal(readAgentGet({ code: 0, stdout: '{"result":{}}', stderr: "" }).state, "unknown");
  });
});

describe("readAgentGet: properties", () => {
  test("any failure without agent_not_found is unknown, never absent", () => {
    forAll(
      gen.record({ code: gen.int(1, 255), stdout: gen.string(TEXT_ALPHABET), stderr: gen.string(TEXT_ALPHABET) }),
      (raw) => {
        if ((raw.stdout + raw.stderr).includes("agent_not_found")) return;
        assert.equal(readAgentGet(raw).state, "unknown");
      },
    );
  });
});

describe("orch-dispatch.ts", () => {
  test("a worker is started with its agent name as its pi session name", () => {
    const text = readFileSync(join(import.meta.dirname, "..", "orch-dispatch.ts"), "utf8");
    const startArgs = /const startArgs = \[([\s\S]*?)\];/.exec(text)?.[1] ?? "";
    assert.match(startArgs, /"--",[\s\S]*"--name",\s*params\.agent,/);
  });

  test("reads every herdr agent get through readAgentGet", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const text = readFileSync(join(import.meta.dirname, "..", "orch-dispatch.ts"), "utf8");
    const calls = text.match(/"agent",\s*"get"/g) ?? [];
    assert.equal(calls.length, 1, "one herdr agent get call site");
    assert.match(text, /readAgentGet\(await sh\(pi, "herdr", \["agent", "get", target\]\)\)/);
  });
});
