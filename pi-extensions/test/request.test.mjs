// The human's own words, saved with a package. Session entries have the shape pi gives
// ctx.sessionManager.getBranch().

import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";

import { readRequest, saveRequest, wordsOf } from "../lib/request.ts";

let cwd;
beforeEach(() => (cwd = mkdtempSync(join(tmpdir(), "request-test-"))));
afterEach(() => rmSync(cwd, { recursive: true, force: true }));

const said = (content, role = "user") => ({ type: "message", message: { role, content } });

test("only what the human typed counts, exactly as typed", () => {
  const entries = [
    { type: "model_change", modelId: "x" },
    said("print `in 2.0s`\n  keep  the spaces"),
    said([{ type: "text", text: "I will" }], "assistant"),
    said("exit 0", "toolResult"),
    said("RELAY_EVENT: TASK=T1 AGENT=t1_executor STATUS=settled"),
    said([{ type: "text", text: "and " }, { type: "image", data: "" }, { type: "text", text: "this" }]),
    said("  \n"),
  ];
  assert.deepEqual(wordsOf(entries), ["print `in 2.0s`\n  keep  the spaces", "and this"]);
});

test("a saved request is not written again, so later messages cannot change it", () => {
  saveRequest(cwd, "T1", ["add b"]);
  saveRequest(cwd, "T1", ["add b", "something else"]);
  assert.deepEqual(readRequest(cwd, "T1"), ["add b"]);
});

test("a correction keeps the words of the package it replaces, once each", () => {
  saveRequest(cwd, "T1", ["add b", "in green"]);
  saveRequest(cwd, "T2", ["in green", "no, in blue"], "T1");
  assert.deepEqual(readRequest(cwd, "T2"), ["add b", "in green", "no, in blue"]);
});

test("without words nothing is written", () => {
  saveRequest(cwd, "T1", []);
  assert.equal(readRequest(cwd, "T1"), null);
});
