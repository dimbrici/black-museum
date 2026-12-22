// Tests for lib/session-turn.mjs: checking for a fresh `orch_report` result file and,
// when none exists, reading the worker's final message out of its pi session file.
//
// Example tests pin the shapes pi really writes; property tests pin the invariants
// over arbitrary session histories (see ./property.mjs for replaying a failure).

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";

import { freshResult, lastSavedTurn, lastTurnEnd, readSessionTail, resultStatus } from "../lib/session-turn.mjs";
import { forAll, gen, TEXT_ALPHABET } from "./property.mjs";

const SCRIPT = join(import.meta.dirname, "..", "lib", "session-turn.mjs");
const ARMED = Date.parse("2026-12-03T10:00:00.000Z");
const iso = (ms) => new Date(ms).toISOString();

// --- entry builders: the shapes pi writes (verified against ~/.pi/agent/sessions) ---

let nextId = 0;
const newId = () => (nextId += 1).toString(16).padStart(8, "0");

function assistant({ text = "done", stopReason = "stop", at = ARMED + 1000, extraParts = [] } = {}) {
  const content = [...extraParts, ...(text === null ? [] : [{ type: "text", text }])];
  if (stopReason === "toolUse") content.push({ type: "toolCall", id: "c1", name: "bash", arguments: {} });
  return {
    type: "message",
    id: newId(),
    parentId: null,
    timestamp: iso(at),
    message: { role: "assistant", content, stopReason, timestamp: at },
  };
}
const toolResult = (at = ARMED + 1000) => ({
  type: "message",
  id: newId(),
  timestamp: iso(at),
  message: { role: "toolResult", toolCallId: "c1", content: [{ type: "text", text: "ok" }] },
});
const user = (at = ARMED + 1000) => ({
  type: "message",
  id: newId(),
  timestamp: iso(at),
  message: { role: "user", content: [{ type: "text", text: "do the task" }] },
});
const meta = (type, at = ARMED + 1000) => ({ type, id: newId(), timestamp: iso(at), data: {} });
const jsonl = (entries) => entries.map((entry) => JSON.stringify(entry)).join("\n") + "\n";

// --- examples ---------------------------------------------------------------------

describe("lastTurnEnd: examples", () => {
  test("an assistant message that stopped is a turn end, with its text", () => {
    const end = assistant({ text: "IMPLEMENTATION_READY_FOR_REVIEW: T9\nall green" });
    const found = lastTurnEnd(jsonl([user(), assistant({ stopReason: "toolUse" }), toolResult(), end]), ARMED);
    assert.deepEqual(found, { id: end.id, text: "IMPLEMENTATION_READY_FOR_REVIEW: T9\nall green", stopReason: "stop" });
  });

  test("a turn still calling tools is not a turn end", () => {
    assert.equal(lastTurnEnd(jsonl([user(), assistant({ stopReason: "toolUse" })]), ARMED), null);
    assert.equal(lastTurnEnd(jsonl([user(), assistant({ stopReason: "toolUse" }), toolResult()]), ARMED), null);
  });

  test("a submitted prompt with no answer yet is not a turn end", () => {
    assert.equal(lastTurnEnd(jsonl([assistant(), user()]), ARMED), null);
  });

  test("a turn that ended before the relay was armed is stale", () => {
    assert.equal(lastTurnEnd(jsonl([assistant({ at: ARMED - 1 })]), ARMED), null);
    assert.equal(lastTurnEnd(jsonl([assistant({ at: ARMED })]), ARMED), null);
  });

  test("error and aborted turns are turn ends that report their stopReason", () => {
    for (const stopReason of ["error", "aborted"]) {
      const end = assistant({ text: null, stopReason });
      assert.deepEqual(lastTurnEnd(jsonl([end]), ARMED), { id: end.id, text: "", stopReason });
    }
  });

  test("thinking and tool-call parts are not part of the report text", () => {
    const end = assistant({ text: "the report", extraParts: [{ type: "thinking", thinking: "hmm" }] });
    assert.equal(lastTurnEnd(jsonl([end]), ARMED).text, "the report");
  });

  test("empty input, garbage and a torn first line never throw", () => {
    assert.equal(lastTurnEnd("", ARMED), null);
    assert.equal(lastTurnEnd("not json\n{also not", ARMED), null);
    const end = assistant();
    assert.equal(lastTurnEnd(`ssage":{"role":"assistant"}}\n${jsonl([end])}`, ARMED).id, end.id);
  });
});

describe("freshResult and settles", () => {
  let dir;
  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "fresh-result-"));
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  const result = (outcome, mtimeMs = ARMED + 1000) => {
    const file = join(dir, "r.md.result.json");
    writeFileSync(file, JSON.stringify({ kind: "review", outcome, summary: "s" }));
    utimesSync(file, mtimeMs / 1000, mtimeMs / 1000);
    return file;
  };

  test("a result written after the arm time is fresh", () => {
    assert.equal(freshResult(result("pass"), ARMED).result.outcome, "pass");
  });
  test("a result from before the arm time is stale", () => {
    assert.equal(freshResult(result("pass", ARMED - 1000), ARMED), null);
  });
  test("a missing or unreadable result is null", () => {
    assert.equal(freshResult(join(dir, "none.json"), ARMED), null);
    writeFileSync(join(dir, "bad.json"), "{");
    assert.equal(freshResult(join(dir, "bad.json"), 0), null);
  });
  test("every outcome settles except a question and no_report", () => {
    assert.equal(resultStatus({ outcome: "pass" }), "settled");
    assert.equal(resultStatus({ outcome: "blocked" }), "settled");
    assert.equal(resultStatus({ outcome: "question" }), "question");
    assert.equal(resultStatus({ outcome: "no_report" }), "turn_ended");
    assert.equal(resultStatus(null), "turn_ended");
  });
});

// --- properties -------------------------------------------------------------------

const ROLES_MIDTURN = ["toolUse-assistant", "toolResult", "user"];
const META_TYPES = ["custom", "custom_message", "model_change", "thinking_level_change", "compaction", "session_info"];

// An arbitrary history: any mix of entries, all after the arm time.
const anyEntry = gen.oneOf(
  (rand) => assistant({ text: gen.string(TEXT_ALPHABET)(rand), stopReason: gen.pick(["stop", "toolUse", "error", "aborted"])(rand) }),
  () => toolResult(),
  () => user(),
  (rand) => meta(gen.pick(META_TYPES)(rand)),
);
const history = gen.array(anyEntry, 12);

describe("lastTurnEnd: properties", () => {
  test("a history ending mid-turn never reports a turn end", () => {
    forAll(gen.record({ prefix: history, tail: gen.pick(ROLES_MIDTURN) }), ({ prefix, tail }) => {
      const last = tail === "toolUse-assistant" ? assistant({ stopReason: "toolUse" }) : tail === "user" ? user() : toolResult();
      assert.equal(lastTurnEnd(jsonl([...prefix, last]), ARMED), null);
    });
  });

  test("the newest stopped assistant message wins over any earlier history", () => {
    forAll(
      gen.record({ prefix: history, text: gen.string(TEXT_ALPHABET), stopReason: gen.pick(["stop", "error", "aborted"]) }),
      ({ prefix, text, stopReason }) => {
        const end = assistant({ text, stopReason });
        assert.deepEqual(lastTurnEnd(jsonl([...prefix, end]), ARMED), { id: end.id, text, stopReason });
      },
    );
  });

  test("metadata entries after a turn end never change the answer", () => {
    forAll(gen.record({ prefix: history, after: gen.array(gen.pick(META_TYPES), 6) }), ({ prefix, after }) => {
      const end = assistant();
      const bare = lastTurnEnd(jsonl([...prefix, end]), ARMED);
      const withMeta = lastTurnEnd(jsonl([...prefix, end, ...after.map((type) => meta(type))]), ARMED);
      assert.deepEqual(withMeta, bare);
    });
  });

  test("a turn end at or before the arm time is never reported, whatever came before", () => {
    forAll(gen.record({ prefix: history, before: gen.int(0, 10_000_000) }), ({ prefix, before }) => {
      assert.equal(lastTurnEnd(jsonl([...prefix, assistant({ at: ARMED - before })]), ARMED), null);
    });
  });

  test("text of any shape round-trips exactly, split across parts in order", () => {
    forAll(gen.array(gen.string(TEXT_ALPHABET), 4), (parts) => {
      const end = assistant({ text: null, extraParts: parts.map((text) => ({ type: "text", text })) });
      assert.equal(lastTurnEnd(jsonl([end]), ARMED).text, parts.join(""));
    });
  });

  test("any input whatsoever returns null or a turn end, and never throws", () => {
    forAll(gen.string(TEXT_ALPHABET, 400), (text) => {
      const found = lastTurnEnd(text, ARMED);
      assert.ok(found === null || typeof found.id === "string");
    });
  });
});

// --- the last saved turn, as orch_status reads it ----------------------------------

describe("lastSavedTurn", () => {
  let dir;
  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "last-saved-turn-"));
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  // Writes a saved turn file and stamps its mtime (seconds since the epoch).
  const saved = (name, text, mtimeSec) => {
    const file = join(dir, name);
    writeFileSync(file, text, "utf8");
    utimesSync(file, mtimeSec, mtimeSec);
    return file;
  };

  test("no folder at all is null, not an error", () => {
    assert.equal(lastSavedTurn(join(dir, "missing"), "T9"), null);
  });

  test("an empty folder is null", () => {
    assert.equal(lastSavedTurn(dir, "T9"), null);
  });

  test("picks the newest of two saved turns of the task", () => {
    saved("T9-turn-old.md", "READY: T9 first", 1_000_000_000);
    const newest = saved("T9-turn-new.md", "READY: T9 second", 1_000_000_100);
    const found = lastSavedTurn(dir, "T9");
    assert.equal(found.file, newest);
    assert.equal(found.excerpt, "READY: T9 second");
    assert.equal(found.savedAt, new Date(1_000_000_100 * 1000).toISOString());
  });

  test("files of another task are ignored, even when newer", () => {
    const mine = saved("T9-turn-a.md", "READY: T9", 1_000_000_000);
    saved("OTHER-turn-b.md", "READY: OTHER", 1_000_000_500);
    saved("T9-IMPL-turn-c.md", "READY: T9-IMPL", 1_000_000_600);
    assert.equal(lastSavedTurn(dir, "T9").file, mine);
  });

  test("the excerpt is the first 200 characters with whitespace collapsed", () => {
    saved("T9-turn-a.md", `first\n\n   line\tof text ${"x".repeat(300)}`, 1_000_000_000);
    const { excerpt } = lastSavedTurn(dir, "T9");
    assert.equal(excerpt.length, 200);
    assert.ok(excerpt.startsWith("first line of text xxx"));
    assert.ok(!/\s{2}|\n|\t/.test(excerpt));
  });
});

// --- the tail read and the command line the relay calls ---------------------------

describe("readSessionTail and the CLI", () => {
  let dir;
  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "session-turn-"));
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  test("a tail read drops the torn first line and keeps whole entries", () => {
    const end = assistant({ text: "x".repeat(50) });
    const file = join(dir, "s.jsonl");
    writeFileSync(file, jsonl([user(), toolResult(), end]));
    const tail = readSessionTail(file, JSON.stringify(end).length + 20);
    assert.equal(lastTurnEnd(tail, ARMED).id, end.id);
    assert.ok(tail.split("\n").filter(Boolean).every((line) => JSON.parse(line)));
  });

  test("property: any tail size finds the turn end when the whole entry fits", () => {
    const end = assistant({ text: "the report" });
    const file = join(dir, "p.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ stopReason: "toolUse" }), toolResult(), end]));
    const fits = JSON.stringify(end).length + 1;
    forAll(gen.int(1, 4000), (bytes) => {
      const found = lastTurnEnd(readSessionTail(file, bytes), ARMED);
      if (bytes >= fits) assert.equal(found?.id, end.id);
      else assert.equal(found, null);
    });
  });

  const cli = (...args) => spawnSync(process.execPath, [SCRIPT, ...args], { encoding: "utf8" });

  test("CLI on a turn end saves the final message and prints one tab-separated line", () => {
    const end = assistant({ text: "READY: T9\nline two\twith tab" });
    const file = join(dir, "s.jsonl");
    writeFileSync(file, jsonl([user(), end]));
    const out = cli(file, String(ARMED), join(dir, "none.result.json"), dir, "T9-IMPL");
    assert.equal(out.status, 0, out.stderr);
    const [id, status, final, stop, excerpt, outcome] = out.stdout.trimEnd().split("\t");
    assert.equal(id, end.id);
    assert.equal(status, "turn_ended");
    assert.equal(outcome, "none");
    assert.equal(final, join(dir, `T9-IMPL-turn-${end.id}.md`));
    assert.equal(readFileSync(final, "utf8"), "READY: T9\nline two\twith tab");
    assert.equal(stop, "stop");
    assert.equal(excerpt, "READY: T9 line two with tab");
  });

  test("CLI saves a turn's final message once and never rewrites it", () => {
    const end = assistant({ text: "READY: T9 first" });
    const file = join(dir, "once.jsonl");
    writeFileSync(file, jsonl([user(), end]));
    const first = cli(file, String(ARMED), join(dir, "none.json"), dir, "T9").stdout.split("\t")[2];
    writeFileSync(first, "what the Orchestrator already read");
    const again = cli(file, String(ARMED), join(dir, "none.json"), dir, "T9").stdout.split("\t")[2];
    assert.equal(again, first);
    assert.equal(readFileSync(first, "utf8"), "what the Orchestrator already read");
  });

  test("CLI leaves no temporary file behind in the turns folder", () => {
    const file = join(dir, "tmp.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ text: "READY: T9" })]));
    const out = join(dir, "turns");
    mkdirSync(out);
    cli(file, String(ARMED), join(dir, "none.json"), out, "T9");
    assert.deepEqual(readdirSync(out).filter((name) => !name.endsWith(".md")), []);
  });

  test("CLI prints nothing when no turn has ended, or the file is missing", () => {
    const file = join(dir, "s.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ stopReason: "toolUse" })]));
    assert.equal(cli(file, String(ARMED), join(dir, "none.json"), dir, "T").stdout, "");
    assert.equal(cli(join(dir, "missing.jsonl"), String(ARMED), join(dir, "none.json"), dir, "T").stdout, "");
  });

  test("CLI: a fresh result settles, even with no final message after the tool call", () => {
    const file = join(dir, "r.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ stopReason: "toolUse" })]));
    const result = join(dir, "T9.md.result.json");
    writeFileSync(result, JSON.stringify({ kind: "review", outcome: "fail", summary: "two findings", at: "2026-12-21T10:00:00.000Z" }));
    const [id, status, final, stop, excerpt, outcome] = cli(file, String(ARMED), result, dir, "T9").stdout.trimEnd().split("\t");
    assert.match(id, /^result-\d+-fail-/);
    assert.deepEqual([status, final, stop, excerpt, outcome], ["settled", result, "orch_report", "two findings", "fail"]);
  });

  test("CLI: two results with the same mtime still get distinct ids when outcome or timestamp differs", () => {
    const file = join(dir, "same-mtime.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ stopReason: "toolUse" })]));
    const result = join(dir, "T9.md.result.json");
    const ts = (ARMED + 5000) / 1000;
    writeFileSync(result, JSON.stringify({ kind: "implementation", outcome: "question", reason: "Which?", at: "2026-12-21T10:00:01.000Z" }));
    utimesSync(result, ts, ts);
    const id1 = cli(file, String(ARMED), result, dir, "T9").stdout.split("\t")[0];
    writeFileSync(result, JSON.stringify({ kind: "implementation", outcome: "ready", summary: "done", at: "2026-12-21T10:00:02.000Z" }));
    utimesSync(result, ts, ts);
    const id2 = cli(file, String(ARMED), result, dir, "T9").stdout.split("\t")[0];
    assert.notEqual(id1, id2);
  });

  test("CLI: a question keeps the lane open and carries the question", () => {
    const file = join(dir, "q.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ stopReason: "toolUse" })]));
    const result = join(dir, "T9.md.result.json");
    writeFileSync(result, JSON.stringify({ kind: "implementation", outcome: "question", reason: "Which API version?", summary: "" }));
    const fields = cli(file, String(ARMED), result, dir, "T9").stdout.trimEnd().split("\t");
    assert.deepEqual(fields.slice(1), ["question", result, "orch_report", "Which API version?", "question"]);
  });

  test("CLI: a no_report result is a turn end that names its outcome, even without a readable session file", () => {
    const file = join(dir, "n.jsonl");
    writeFileSync(file, jsonl([user(), assistant({ text: "I think it is fine" })]));
    const result = join(dir, "T9.md.result.json");
    writeFileSync(result, JSON.stringify({ kind: "review", outcome: "no_report", summary: "stopped early" }));
    const fields = cli(file, String(ARMED), result, dir, "T9").stdout.trimEnd().split("\t");
    assert.equal(fields[1], "turn_ended");
    assert.equal(fields[5], "no_report");
    const noSession = cli(join(dir, "missing.jsonl"), String(ARMED), result, dir, "T9").stdout.trimEnd().split("\t");
    assert.deepEqual(noSession.slice(1), ["turn_ended", "-", "settle_hook", "stopped early", "no_report"]);
  });

  test("CLI property: the printed line always has six non-empty fields", () => {
    const file = join(dir, "c.jsonl");
    forAll(
      gen.record({ text: gen.string(TEXT_ALPHABET), stopReason: gen.pick(["stop", "error", "aborted"]) }),
      ({ text, stopReason }) => {
        writeFileSync(file, jsonl([assistant({ text, stopReason })]));
        const fields = cli(file, String(ARMED), join(dir, "none.json"), dir, "T").stdout.replace(/\n$/, "").split("\t");
        assert.equal(fields.length, 6);
        assert.ok(fields.every((field) => field.length > 0 && !field.includes("\n")), JSON.stringify(fields));
      },
      { runs: 25 },
    );
  });
});
