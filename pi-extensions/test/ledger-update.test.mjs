// Tests for the ledger write rules: what is written, what is refused, and that a refusal
// leaves the ledger exactly as it was.
//
// These drive pi-extensions/lib/ledger-update.ts directly, so they need no pi install and
// run in CI. The tool entry is tested separately in ledger-update-entry.test.mjs.
// Every case works in its own temp directory, and every directory is removed afterwards.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, beforeEach, describe, test } from "node:test";

import { ledgerUpdate } from "../lib/ledger-update.ts";

const made = [];
let root;
let ledger;

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "ledger-update-test-"));
  made.push(root);
  ledger = join(root, ".planning", "ledger");
  mkdirSync(ledger, { recursive: true });
});
after(() => {
  for (const dir of made) rmSync(dir, { recursive: true, force: true });
});

/** Every file under root, with its bytes: what a refusal must leave unchanged. */
function snapshot() {
  const files = {};
  for (const rel of readdirSync(root, { recursive: true })) {
    const full = join(root, rel);
    if (statSync(full).isFile()) files[rel] = readFileSync(full, "utf8");
  }
  return files;
}

function seed(name, content) {
  writeFileSync(join(ledger, name), content, "utf8");
}

function read(name) {
  return readFileSync(join(ledger, name), "utf8");
}

function write(params) {
  return ledgerUpdate({ cwd: root, ...params });
}

/** Asserts the call was refused as a ledger refusal. Callers branch on the name, not the text. */
function refused(fn) {
  assert.throws(fn, (error) => error.name === "LedgerRefusal");
}

describe("create", () => {
  test("writes a new file and returns its name and its size on disk", () => {
    const result = write({ operation: "create", file: "T280-decision.md", body: "# T280\n\nArm Y chosen." });
    assert.equal(read("T280-decision.md"), "# T280\n\nArm Y chosen.\n");
    assert.equal(result.file, "T280-decision.md");
    assert.equal(result.size, statSync(join(ledger, "T280-decision.md")).size);
  });

  test("refuses an existing file and leaves its bytes alone", () => {
    seed("T1-state.md", "original line\n");
    const before = snapshot();
    refused(() => write({ operation: "create", file: "T1-state.md", body: "replacement" }));
    assert.deepEqual(snapshot(), before);
  });
});

describe("append", () => {
  test("adds the heading and body at the end and keeps the old bytes as a prefix", () => {
    const old = "# T2\n\nfirst event\n";
    seed("T2-events.md", old);
    write({ operation: "append", file: "T2-events.md", heading: "Second event", body: "second event body" });
    const now = read("T2-events.md");
    assert.ok(now.startsWith(old), "existing content changed");
    assert.ok(now.split("\n").includes("## Second event"), "heading is not on its own line");
    assert.ok(now.endsWith("second event body\n"), "body is not at the end");
  });

  test("refuses a file that does not exist and creates nothing", () => {
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T3-missing.md", heading: "h", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  test("refuses a symlink, and the file it points to is not written", () => {
    const outside = join(root, "outside.md");
    writeFileSync(outside, "outside original\n", "utf8");
    symlinkSync(outside, join(ledger, "T4-link.md"));
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T4-link.md", heading: "h", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  test("refuses a directory with the same name, and writes nothing", () => {
    mkdirSync(join(ledger, "T11-dir.md"));
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T11-dir.md", heading: "h", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  test("refuses an unknown operation and never falls through to append", () => {
    seed("T12.md", "keep me\n");
    const before = snapshot();
    refused(() => write({ operation: "replace", file: "T12.md", heading: "h", body: "b" }));
    refused(() => write({ operation: "delete", file: "T12.md", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  // The separator before the new heading depends on how the file ends. Each case is
  // checked byte for byte, because a missing blank line breaks the Markdown structure.
  test("after a file that ends in a blank line, adds no extra separator", () => {
    seed("S1.md", "a\n\n");
    write({ operation: "append", file: "S1.md", heading: "h", body: "b" });
    assert.equal(read("S1.md"), "a\n\n## h\n\nb\n");
  });

  test("after a file with no final newline, adds a blank line first", () => {
    seed("S2.md", "a");
    write({ operation: "append", file: "S2.md", heading: "h", body: "b" });
    assert.equal(read("S2.md"), "a\n\n## h\n\nb\n");
  });

  test("into an empty file, writes the section with no leading blank line", () => {
    seed("S3.md", "");
    write({ operation: "append", file: "S3.md", heading: "h", body: "b" });
    assert.equal(read("S3.md"), "## h\n\nb\n");
  });
});

describe("file names", () => {
  const refusedNames = [
    "../escape.md",
    "sub/x.md",
    "/tmp/abs.md",
    "a\\b.md",
    "notes.txt",
    ".hidden.md",
    "x..md",
    "noext",
    "a\n.md",
    "a\r.md",
    "a\tb.md",
    "a\x00b.md",
    "a\x7fb.md",
  ];
  for (const file of refusedNames) {
    test(`refuses ${JSON.stringify(file)} and writes nothing`, () => {
      const before = snapshot();
      refused(() => write({ operation: "create", file, body: "content" }));
      assert.deepEqual(snapshot(), before);
    });
  }

  test("accepts a plain .md name with a space in it", () => {
    write({ operation: "create", file: "T5 notes.md", body: "content" });
    assert.equal(read("T5 notes.md"), "content\n");
  });
});

describe("package files", () => {
  test("create accepts a plain .package.yaml name", () => {
    write({ operation: "create", file: "T12.package.yaml", body: "id: T12" });
    assert.equal(read("T12.package.yaml"), "id: T12\n");
  });

  test("create refuses an existing package file", () => {
    seed("T12.package.yaml", "id: T12\n");
    refused(() => write({ operation: "create", file: "T12.package.yaml", body: "id: T13" }));
    assert.equal(read("T12.package.yaml"), "id: T12\n");
  });

  for (const file of ["../x.package.yaml", "sub/x.package.yaml", ".x.package.yaml", "x..package.yaml", "a\nb.package.yaml", "x.yaml"]) {
    test(`refuses ${JSON.stringify(file)}`, () => {
      const before = snapshot();
      refused(() => write({ operation: "create", file, body: "id: x" }));
      assert.deepEqual(snapshot(), before);
    });
  }

  test("append to a package file is refused and says it is written once", () => {
    seed("T12.package.yaml", "id: T12\n");
    assert.throws(
      () => write({ operation: "append", file: "T12.package.yaml", heading: "h", body: "b" }),
      (error) => error.name === "LedgerRefusal" && /written once/.test(error.message) && /new package id/.test(error.message),
    );
    assert.equal(read("T12.package.yaml"), "id: T12\n");
  });
});

describe("content", () => {
  for (const body of ["", "   ", "\n\t\n"]) {
    test(`refuses an empty or whitespace-only body ${JSON.stringify(body)}`, () => {
      const before = snapshot();
      refused(() => write({ operation: "create", file: "T6.md", body }));
      assert.deepEqual(snapshot(), before);
    });
  }

  test("refuses an empty heading on append", () => {
    seed("T7.md", "x\n");
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T7.md", heading: "  ", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  const markerBodies = {
    "retrieval reference": "see [old read output: 60 lines, 3163 chars hidden · context_retrieve id=26a8e412b4]",
    "client-side trim phrase": "3163 chars hidden here by a client-side trim",
  };
  for (const [kind, body] of Object.entries(markerBodies)) {
    test(`refuses a body carrying a ${kind} marker, on create and on append`, () => {
      seed("T8.md", "keep me\n");
      const before = snapshot();
      refused(() => write({ operation: "create", file: "T8-new.md", body }));
      refused(() => write({ operation: "append", file: "T8.md", heading: "h", body }));
      assert.deepEqual(snapshot(), before);
    });
  }

  test("refuses a heading carrying a marker", () => {
    seed("T9.md", "keep me\n");
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T9.md", heading: "context_retrieve id=0123456789", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  test("accepts prose that only mentions markers, and writes it", () => {
    write({
      operation: "create",
      file: "T10-prose.md",
      body: "The check found zero 'chars hidden' markers and no context_retrieve references.",
    });
    assert.ok(read("T10-prose.md").includes("zero 'chars hidden' markers"));
  });
});

describe("supersedes", () => {
  const old = "# T11\n\n## Accepted\n\nP1 accepted on Monday\n";

  test("a correction names the section it replaces, and the old section stays", () => {
    seed("T11.md", old);
    write({ operation: "append", file: "T11.md", heading: "Accepted (corrected)", supersedes: "Accepted", body: "P1 accepted on Tuesday" });
    const now = read("T11.md");
    assert.ok(now.startsWith(old), "existing content changed");
    assert.ok(now.endsWith("## Accepted (corrected)\n\nSupersedes: Accepted\n\nP1 accepted on Tuesday\n"), now);
  });

  test("refuses to supersede a section the file does not have, and writes nothing", () => {
    seed("T12.md", old);
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T12.md", heading: "Fix", supersedes: "Rejected", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  test("matches a whole heading line only, not part of one or a line of text", () => {
    seed("T13.md", old);
    const before = snapshot();
    refused(() => write({ operation: "append", file: "T13.md", heading: "Fix", supersedes: "Accept", body: "b" }));
    refused(() => write({ operation: "append", file: "T13.md", heading: "Fix", supersedes: "P1 accepted on Monday", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  test("refuses supersedes on create, which has no earlier section", () => {
    const before = snapshot();
    refused(() => write({ operation: "create", file: "T14.md", supersedes: "Accepted", body: "b" }));
    assert.deepEqual(snapshot(), before);
  });

  for (const [kind, supersedes] of Object.entries({
    empty: "  ",
    "multi-line": "Accepted\n## Other",
    marker: "context_retrieve id=0123456789",
  })) {
    test(`refuses a ${kind} supersedes value, and writes nothing`, () => {
      seed("T15.md", old);
      const before = snapshot();
      refused(() => write({ operation: "append", file: "T15.md", heading: "Fix", supersedes, body: "b" }));
      assert.deepEqual(snapshot(), before);
    });
  }
});

describe("fix loop", () => {
  const append = (heading, body = "b", supersedes) =>
    write({ operation: "append", file: "T30.md", heading, body, supersedes });
  const cycles = (n) => {
    for (let i = 1; i <= n; i++) append(`Fix cycle ${i}`, `round ${i}`);
  };
  beforeEach(() => seed("T30.md", "# T30\n\nstart\n"));

  test("allows three fix cycles and refuses the fourth", () => {
    cycles(3);
    const before = snapshot();
    assert.throws(() => append("Fix cycle 4"), (e) => e.name === "LedgerRefusal" && /capped at three fix cycles/.test(e.message));
    assert.deepEqual(snapshot(), before);
  });

  test("a superseded fix cycle does not count, and a replacement adds none", () => {
    cycles(3);
    append("Fix cycle 3 (corrected)", "again", "Fix cycle 3");
    refused(() => append("Fix cycle 4"));
    append("Fix cycle 2 (corrected)", "again", "Fix cycle 2");
  });

  test("refuses Loop stopped without a valid reason, and lists the reasons", () => {
    refused(() => append("Loop stopped", "no reason here"));
    assert.throws(() => append("Loop stopped", "reason: tired"), /max_cycles/);
    append("Loop stopped", "reason: max_cycles");
  });

  test("refuses a closing state after a fix cycle until the loop stop is recorded", () => {
    cycles(1);
    for (const state of ["ACCEPTED", "AWAITING_INTEGRATION", "INTEGRATED", "BLOCKED", "ESCALATED", "ACCEPTED with notes"]) {
      assert.throws(() => append(state), (e) => /record why the fix loop stopped first/.test(e.message));
    }
    append("REVIEWING");
    append("Loop stopped", "reason: completed");
    append("ACCEPTED");
  });

  test("a fix cycle after a Loop stopped needs a new Loop stopped before closing", () => {
    cycles(1);
    append("Loop stopped", "reason: no_progress");
    append("Fix cycle 2");
    refused(() => append("BLOCKED"));
  });

  test("closing states are free when there is no fix cycle", () => {
    append("ACCEPTED");
  });
});

describe("package files are checked when created", () => {
  const PACKAGE = `id: T1
objective: "do the thing"
risk: LOW
base: main
branch: pkg/T1
owned_paths: [src/a.py]
specs_none: "no spec section"
contract:
  - {id: C1, claim: "a works", evidence: "make test"}
checks: ["true"]
report: .planning/ledger/T1-report.md
`;

  function installChecker() {
    const dir = join(root, ".planning", "orch", "roles");
    mkdirSync(dir, { recursive: true });
    copyFileSync(join(import.meta.dirname, "..", "..", "framework", "helpers", "package_file.py"), join(dir, "package_file.py"));
  }

  const create = (body, file = "T1.package.yaml") => ledgerUpdate({ cwd: root, operation: "create", file, body });

  test("a valid package is written", () => {
    installChecker();
    create(PACKAGE);
    assert.equal(readFileSync(join(ledger, "T1.package.yaml"), "utf8"), PACKAGE);
  });

  test("a package without report and with hyphenated contract ids is refused, naming each problem", () => {
    installChecker();
    const bad = PACKAGE.replace("report: .planning/ledger/T1-report.md\n", "").replace("id: C1", "id: C-1");
    const before = snapshot();
    assert.throws(() => create(bad), (e) => /not a valid package file/.test(e.message) && /report/.test(e.message) && /C-1/.test(e.message));
    assert.deepEqual(snapshot(), before);
  });

  test("a base that is no local branch is refused, and the same id can be used again", () => {
    installChecker();
    execFileSync("git", ["init", "-q", "-b", "main", root]);
    execFileSync("git", ["-C", root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "a"]);
    const sha = execFileSync("git", ["-C", root, "rev-parse", "HEAD"], { encoding: "utf8" }).trim();
    assert.throws(() => create(PACKAGE.replace("base: main", `base: ${sha}`)), /base must be a local branch, such as main/);
    create(PACKAGE);
    assert.equal(readFileSync(join(ledger, "T1.package.yaml"), "utf8"), PACKAGE);
  });

  test("a checker from an older install, which takes only a path, still works", () => {
    installChecker();
    const old = 'import sys\nsys.exit(0 if len(sys.argv) == 2 else 2)\n';
    writeFileSync(join(root, ".planning", "orch", "roles", "package_file.py"), old);
    create(PACKAGE);
    assert.equal(readFileSync(join(ledger, "T1.package.yaml"), "utf8"), PACKAGE);
  });

  test("an id that does not match the file name is refused", () => {
    installChecker();
    assert.throws(() => create(PACKAGE, "T2.package.yaml"), /does not match the file name/);
  });

  test("without the checker the body is written as before", () => {
    create("anything: goes\n");
    assert.equal(readFileSync(join(ledger, "T1.package.yaml"), "utf8"), "anything: goes\n");
  });

  test("markdown files are never checked", () => {
    installChecker();
    ledgerUpdate({ cwd: root, operation: "create", file: "T1.md", body: "# T1\n" });
  });
});

describe("a created package announces its route", () => {
  const PACKAGE = `id: T1
objective: "do the thing"
risk: LOW
base: main
branch: pkg/T1
owned_paths: [src/a.py]
specs_none: "no spec section"
contract:
  - {id: C1, claim: "a works", evidence: "make test"}
checks: ["true"]
report: .planning/ledger/T1-report.md
`;

  function install(size) {
    const roles = join(root, ".planning", "orch", "roles");
    mkdirSync(roles, { recursive: true });
    const helpers = join(import.meta.dirname, "..", "..", "framework", "helpers");
    for (const f of ["package_file.py", "choose_route.py", "checks_record.py"]) copyFileSync(join(helpers, f), join(roles, f));
    writeFileSync(join(roles, "models.yaml"), `implementation:\n  size: ${size}\n`);
  }
  const create = () => ledgerUpdate({ cwd: root, operation: "create", file: "T1.package.yaml", body: PACKAGE });

  test("LOW work is announced as low-risk whatever the model size", () => {
    for (const size of ["small", "large"]) {
      rmSync(join(root, ".planning"), { recursive: true, force: true });
      install(size);
      assert.equal(create().route, "low-risk (risk tier LOW)");
    }
  });

  test("no routing file, no announcement; markdown files never announce", () => {
    assert.equal(create().route, undefined);
    assert.equal(ledgerUpdate({ cwd: root, operation: "create", file: "T1.md", body: "# T1\n" }).route, undefined);
  });
});
