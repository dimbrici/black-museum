// Tests for the ledger_update tool entry, loaded the way pi loads it through jiti.
//
// This is the only test that needs pi. Without pi it skips with an UNVERIFIED reason; the
// write rules themselves are tested without pi in ledger-update.test.mjs. Each case works
// in its own temp directory, and every directory is removed afterwards.

import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, before, beforeEach, describe, test } from "node:test";
import { jitiStaticPath, packageEntry } from "./jiti-path.mjs";

const ENTRY = join(import.meta.dirname, "..", "ledger-update.ts");

let tool;
let loadError;

// A bare checkout has no node_modules, so typebox and pi-ai are resolved from the copies
// pi itself uses, the same way pi resolves them.
async function loadTool() {
  try {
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
    const registered = [];
    const starts = [];
    factory({
      registerTool: (definition) => registered.push(definition),
      on: (event, handler) => event === "session_start" && starts.push(handler),
      getSessionName: () => "orchestrator",
    });
    for (const start of starts) await start({}, {});
    return { tool: registered.find((definition) => definition.name === "ledger_update") };
  } catch (cause) {
    return { error: cause.message };
  }
}

before(async () => {
  ({ tool, error: loadError } = await loadTool());
});

const made = [];
let root;

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "ledger-update-entry-test-"));
  made.push(root);
  mkdirSync(join(root, ".planning", "ledger"), { recursive: true });
});
after(() => {
  for (const dir of made) rmSync(dir, { recursive: true, force: true });
});

function needsTool(t) {
  if (tool) return true;
  t.skip(`UNVERIFIED: pi loader not available (${loadError})`);
  return false;
}

describe("ledger_update entry", () => {
  test("writes under ctx.cwd", async (t) => {
    if (!needsTool(t)) return;
    const result = await tool.execute(
      "call-1",
      { operation: "create", file: "E1.md", body: "entry body" },
      undefined,
      undefined,
      { cwd: root },
    );
    assert.equal(readFileSync(join(root, ".planning", "ledger", "E1.md"), "utf8"), "entry body\n");
    assert.ok(result.content[0].text.includes("E1.md"));
  });

  // pi validates the model's arguments against this schema before execute runs, so an
  // unknown key such as cwd is refused there. execute is called directly in these tests,
  // which skips that step, so the schema is checked here as the contract it is.
  test("the parameter schema refuses unknown keys", async (t) => {
    if (!needsTool(t)) return;
    assert.equal(tool.parameters.additionalProperties, false);
  });

  test("a stray cwd argument from the model cannot move the write elsewhere", async (t) => {
    if (!needsTool(t)) return;
    const other = mkdtempSync(join(tmpdir(), "ledger-update-entry-test-other-"));
    made.push(other);
    await tool.execute(
      "call-3",
      { operation: "create", file: "evil.md", body: "x", cwd: other },
      undefined,
      undefined,
      { cwd: root },
    );
    assert.equal(readFileSync(join(root, ".planning", "ledger", "evil.md"), "utf8"), "x\n");
    assert.deepEqual(readdirSync(other, { recursive: true }), [], "the other directory was written to");
  });

  test("passes supersedes through to the rules", async (t) => {
    if (!needsTool(t)) return;
    writeFileSync(join(root, ".planning", "ledger", "E3.md"), "## Old\n\nold\n");
    await tool.execute(
      "call-4",
      { operation: "append", file: "E3.md", heading: "New", supersedes: "Old", body: "new" },
      undefined,
      undefined,
      { cwd: root },
    );
    assert.ok(readFileSync(join(root, ".planning", "ledger", "E3.md"), "utf8").includes("## New\n\nSupersedes: Old\n\nnew\n"));
  });

  test("a refusal reaches the model as a thrown error, and nothing is written", async (t) => {
    if (!needsTool(t)) return;
    const before = snapshot(root);
    await assert.rejects(
      tool.execute(
        "call-2",
        { operation: "append", file: "E2-missing.md", heading: "h", body: "b" },
        undefined,
        undefined,
        { cwd: root },
      ),
      (error) => error.name === "LedgerRefusal",
    );
    assert.deepEqual(snapshot(root), before);
  });
});

/** Every file under a directory, with its bytes. */
function snapshot(dir) {
  const files = {};
  for (const rel of readdirSync(dir, { recursive: true })) {
    const full = join(dir, rel);
    if (statSync(full).isFile()) files[rel] = readFileSync(full, "utf8");
  }
  return files;
}
