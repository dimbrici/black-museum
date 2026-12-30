// The lesson store: bug files that are never changed, lesson files that link them, and an
// index built by code. Real files and a real Git repository.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { checkLessons, listLessons, learn } from "../lib/lessons.ts";

let repo;
const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" });
const commit = () => {
  git("add", "-A");
  git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x", "--no-verify");
};
const commit_base = () => {
  git("config", "user.name", "t");
  git("config", "user.email", "t@example.com");
  git("commit", "-qm", "base", "--allow-empty", "--no-verify");
};
const file = (name) => path.join(repo, ".planning/lessons", name);
const read = (name) => fs.readFileSync(file(name), "utf8");
const bugs = () => fs.readdirSync(file("bugs")).sort();

const BUG = {
  lesson: "outside-calls-can-fail",
  rule: "Any outside call can fail, also a lookup.",
  should_have: "a failed payment lookup is retried",
  did: "one failed lookup stopped the whole run",
  test: "def test_lookup():\n    assert run() == 'done'\n",
};
/** A bug's id: the day, and the start of the hash of its test. */
const idOf = (test_, day = "2026-12-30") => `B${day.replaceAll("-", "")}-${createHash("sha256").update(test_.replace(/\n+$/, "")).digest("hex").slice(0, 8)}`;
const ID = idOf(BUG.test);
const other = (n, extra = {}) => ({ ...BUG, rule: undefined, test: `assert ${n}\n`, ...extra });

beforeEach(() => {
  repo = fs.mkdtempSync(path.join(os.tmpdir(), "lessons-"));
  git("init", "-q");
});
afterEach(() => fs.rmSync(repo, { recursive: true, force: true }));

describe("learn", () => {
  test("saves the bug, the lesson that links it, and the index", () => {
    const got = learn(repo, { ...BUG, fix: "commit a1b2c3", in_plan: "no" }, "2026-12-30");
    assert.equal(got.bug, ID);
    assert.equal(
      read(`bugs/${ID}.md`),
      `<!-- markdownlint-disable -->\n<!-- prettier-ignore-start -->\nid: ${ID}\ndate: 2026-12-30\nshould have: a failed payment lookup is retried\n` +
        "did: one failed lookup stopped the whole run\nfix: commit a1b2c3\nin the plan: no\n" +
        "planner had the lesson: none\n\ntest:\n\n```text\ndef test_lookup():\n    assert run() == 'done'\n```\n<!-- prettier-ignore-end -->\n",
    );
    assert.equal(
      read("rules/outside-calls-can-fail.md"),
      `rule: Any outside call can fail, also a lookup.\nbugs: ${ID}\nstatus: on\nreason:\n`,
    );
    assert.match(read("index.md"), /^1 bug \(0 after the planner had it\) \| outside-calls-can-fail \| Any outside/m);
    assert.deepEqual(checkLessons(repo), []);
  });

  test("two branches that learn different bugs make different ids", () => {
    commit_base();
    git("checkout", "-qb", "one");
    learn(repo, BUG, "2026-12-30");
    commit();
    git("checkout", "-qb", "two", "HEAD~1");
    const second = learn(repo, { ...BUG, lesson: "quiet", test: "assert 2\n" }, "2026-12-30").bug;
    commit();
    assert.notEqual(second, ID);
    git("merge", "-q", "--no-edit", "one", "-X", "ours");
    assert.deepEqual(bugs(), [`${ID}.md`, `${second}.md`].sort());
    assert.deepEqual(checkLessons(repo), []);
  });

  test("counts the bugs of a lesson, and those that came after the planner had it", () => {
    learn(repo, BUG, "2026-12-30");
    learn(repo, other(2, { planner_had: "outside-calls-can-fail" }), "2026-12-31");
    learn(repo, { ...other(3), lesson: "report-what-happened", rule: "Report what was done." }, "2026-12-31");
    const lines = read("index.md").split("\n").filter((line) => line.includes("|"));
    assert.deepEqual(lines, [
      "2 bugs (1 after the planner had it) | outside-calls-can-fail | Any outside call can fail, also a lookup.",
      "1 bug (0 after the planner had it) | report-what-happened | Report what was done.",
    ]);
  });

  test("learning the same test again adds nothing and never rewrites the bug", () => {
    learn(repo, BUG, "2026-12-30");
    const before = read(`bugs/${ID}.md`);
    const again = learn(repo, { ...BUG, did: "told another way" }, "2027-01-02");
    assert.equal(again.bug, ID);
    assert.equal(again.saved, false);
    assert.deepEqual(bugs(), [`${ID}.md`]);
    assert.equal(read(`bugs/${ID}.md`), before);
    assert.match(read("rules/outside-calls-can-fail.md"), new RegExp(`^bugs: ${ID}$`, "m"));
  });

  test("finishes a learn that stopped after the bug was saved", () => {
    learn(repo, BUG, "2026-12-30");
    fs.rmSync(file("rules/outside-calls-can-fail.md"));
    assert.equal(learn(repo, BUG, "2026-12-30").bug, ID);
    assert.deepEqual(bugs(), [`${ID}.md`]);
    assert.deepEqual(checkLessons(repo), []);
  });

  test("knows a test with code fences in it again", () => {
    const fenced = { ...BUG, test: "doc = '''\n```\n```` x\n'''\ntest:\nassert doc\n" };
    learn(repo, fenced, "2026-12-30");
    assert.equal(learn(repo, fenced, "2026-12-30").saved, false);
    assert.equal(bugs().length, 1);
  });

  test("changes only the bugs line of a lesson a person edited", () => {
    learn(repo, BUG, "2026-12-30");
    const edited = `rule: My own words,\n      on two lines.\nbugs: ${ID}\nstatus: locked\nreason:\n\nA note of mine.\n`;
    fs.writeFileSync(file("rules/outside-calls-can-fail.md"), edited);
    learn(repo, other(2), "2026-12-31");
    assert.equal(read("rules/outside-calls-can-fail.md"), edited.replace(`bugs: ${ID}`, `bugs: ${ID}, ${idOf("assert 2", "2026-12-31")}`));
    assert.match(read("index.md"), /\| My own words, on two lines\.$/m);
  });

  test("lists a lesson that is off apart, with its reason, and says so", () => {
    learn(repo, BUG, "2026-12-30");
    const name = "rules/outside-calls-can-fail.md";
    fs.writeFileSync(file(name), read(name).replace("status: on", "status: off").replace("reason:", "reason: code is gone"));
    const got = learn(repo, other(2), "2026-12-31");
    assert.match(got.notes.join("\n"), /is off: code is gone/);
    assert.match(read("index.md"), /## Off\n\n2 bugs .*\| outside-calls-can-fail \| .* \(off: code is gone\)/);
  });

  const refusals = [
    ["no test", { ...BUG, test: " \n" }, /failing test/],
    ["no rule for a new lesson", { ...BUG, rule: undefined }, /new lesson.*needs "rule"/],
    ["a bad name", { ...BUG, lesson: "../x" }, /lesson name/],
    ["a field of two lines", { ...BUG, did: "a\nb" }, /"did" must be one line/],
    ["a missing field", { ...BUG, should_have: "" }, /needs "should_have"/],
    ["a wrong in_plan", { ...BUG, in_plan: "maybe" }, /in_plan/],
    ["an unknown field", { ...BUG, shoud_have: "x" }, /unknown field "shoud_have"/],
  ];
  for (const [what, input, message] of refusals) {
    test(`refuses ${what} and writes nothing`, () => {
      assert.throws(() => learn(repo, input, "2026-12-30"), message);
      assert.equal(fs.existsSync(path.join(repo, ".planning")), false);
    });
  }

  test("refuses other words for a lesson that exists", () => {
    learn(repo, BUG, "2026-12-30");
    assert.throws(() => learn(repo, { ...other(2), rule: "Other words." }, "2026-12-31"), /already says/);
    assert.deepEqual(bugs(), [`${ID}.md`]);
  });
});

describe("check", () => {
  test("reports a changed and a removed bug file, until they are put back", () => {
    learn(repo, BUG, "2026-12-30");
    learn(repo, other(2), "2026-12-30");
    commit();
    const first = read(`bugs/${ID}.md`);
    const second = read(`bugs/${idOf("assert 2")}.md`);
    fs.appendFileSync(file(`bugs/${ID}.md`), "edited\n");
    commit();
    fs.rmSync(file(`bugs/${idOf("assert 2")}.md`));
    const problems = checkLessons(repo).join("\n");
    assert.match(problems, new RegExp(`${ID}\\.md was changed`));
    assert.match(problems, new RegExp(`${idOf("assert 2")}\\.md was removed`));
    fs.writeFileSync(file(`bugs/${ID}.md`), first);
    fs.writeFileSync(file(`bugs/${idOf("assert 2")}.md`), second);
    assert.deepEqual(checkLessons(repo), []);
  });

  test("reports broken links and lesson files it cannot read", () => {
    learn(repo, BUG, "2026-12-30");
    fs.writeFileSync(file("rules/gone.md"), "rule: x\nbugs: B009\nstatus: off\nreason:\n");
    fs.writeFileSync(file("rules/typo.md"), "rule: x\nbugs:\nstatus: of\n");
    fs.writeFileSync(file("rules/outside-calls-can-fail.md"), "rule: x\nbugs:\nstatus: on\n");
    const problems = checkLessons(repo).join("\n");
    assert.match(problems, /gone\.md links B009, which does not exist/);
    assert.match(problems, /gone\.md is off and gives no reason/);
    assert.match(problems, /typo\.md: status must be on, off or locked/);
    assert.match(problems, /typo\.md links no bug/);
  });
});

describe("a bug without a lesson", () => {
  test("may wait for one: the check passes and the index names it", () => {
    learn(repo, BUG, "2026-12-30");
    fs.rmSync(file("rules/outside-calls-can-fail.md"));
    assert.deepEqual(checkLessons(repo), []);
    learn(repo, { ...other(2), lesson: "quiet", rule: "Q." }, "2026-12-30");
    assert.match(read("index.md"), new RegExp(`## Waiting for a lesson\n\n${ID}\n`));
    learn(repo, BUG, "2026-12-30");
    assert.doesNotMatch(read("index.md"), /Waiting/);
  });
});

describe("files that something else touched", () => {
  const rules = "rules/outside-calls-can-fail.md";

  test("a bug file starts by telling Markdown tools to leave it alone", () => {
    learn(repo, BUG, "2026-12-30");
    assert.match(read(`bugs/${ID}.md`), /^<!-- markdownlint-disable -->\n<!-- prettier-ignore-start -->\nid: /);
  });

  test("a bug file with other line ends, or rewritten, is still the same bug", () => {
    learn(repo, BUG, "2026-12-30");
    commit();
    const text = read(`bugs/${ID}.md`);
    fs.writeFileSync(file(`bugs/${ID}.md`), text.replaceAll("\n", "\r\n"));
    assert.deepEqual(checkLessons(repo), []);
    assert.equal(learn(repo, BUG, "2026-12-31").saved, false);
    fs.writeFileSync(file(`bugs/${ID}.md`), "cut off");
    assert.equal(learn(repo, BUG, "2026-12-31").bug, ID);
    assert.match(checkLessons(repo).join("\n"), /was changed/);
  });

  const broken = [
    ["merge conflict markers", () => "rule: R.\n<<<<<<< HEAD\nbugs: B1\n=======\nbugs: B2\n>>>>>>> one\nstatus: on\nreason:\n", /conflict/],
    ["a bulleted list of bugs", (id) => `rule: R.\nbugs:\n  - ${id}\nstatus: on\nreason:\n`, /bugs: line/],
    ["a list that is not indented", (id) => `rule: R.\nbugs:\n- ${id}\nstatus: on\nreason:\n`, /bugs: line/],
    ["a numbered list of bugs", (id) => `rule: R.\nbugs:\n1. ${id}\nstatus: on\nreason:\n`, /bugs: line/],
    ["a list that goes on without an indent", (id) => `rule: R.\nbugs: ${id},\n${id}\nstatus: on\nreason:\n`, /bugs: line/],
    ["a note under the bugs line", (id) => `rule: R.\nbugs: ${id}\n  (keep this one)\nstatus: on\nreason:\n`, /bugs: line/],
  ];
  for (const [what, content, message] of broken) {
    test(`refuses to write into a lesson with ${what}, and the check names it`, () => {
      learn(repo, BUG, "2026-12-30");
      const text = content(ID);
      fs.writeFileSync(file(rules), text);
      assert.throws(() => learn(repo, other(2), "2026-12-31"), message);
      assert.equal(read(rules), text);
      assert.equal(bugs().length, 1);
      assert.match(checkLessons(repo).join("\n"), message);
    });
  }

  test("writes into a lesson with harmless notes, rules and underlines", () => {
    learn(repo, BUG, "2026-12-30");
    fs.writeFileSync(file(rules), `Rule: R.\nBugs: ${ID}\n\n- see the runbook\nNotes\n=======\nStatus: on\nReason:\n`);
    learn(repo, other(2), "2026-12-30");
    assert.equal(read(rules), `Rule: R.\nbugs: ${ID}, ${idOf("assert 2")}\n\n- see the runbook\nNotes\n=======\nStatus: on\nReason:\n`);
    assert.deepEqual(checkLessons(repo), []);
  });

  test("reads a status whatever its capitals", () => {
    learn(repo, BUG, "2026-12-30");
    fs.writeFileSync(file(rules), read(rules).replace("status: on", "status: Off").replace("reason:", "reason: gone"));
    assert.deepEqual(listLessons(repo), []);
    assert.deepEqual(checkLessons(repo), []);
  });
});

describe("a bug that comes back", () => {
  const back = { ...BUG, planner_had: "outside-calls-can-fail", fix: "commit d4" };

  test("is a new entry once the planner had the lesson, and the old file stays", () => {
    learn(repo, { ...BUG, fix: "commit a1" }, "2026-12-30");
    const first = read(`bugs/${ID}.md`);
    const got = learn(repo, back, "2027-01-02");
    assert.equal(got.saved, true);
    assert.equal(read(`bugs/${ID}.md`), first);
    assert.match(read("index.md"), /^2 bugs \(1 after the planner had it\)/m);
    assert.equal(learn(repo, back, "2027-01-03").saved, false);
    assert.equal(learn(repo, { ...back, fix: "commit e5" }, "2027-01-04").saved, true);
  });

  test("is not counted again because the planner had some other lesson", () => {
    learn(repo, BUG, "2026-12-30");
    assert.equal(learn(repo, { ...BUG, planner_had: "something-else" }, "2027-01-02").saved, false);
  });
});

describe("list", () => {
  test("shows the lessons that are on, and writes nothing", () => {
    assert.deepEqual(listLessons(repo), []);
    assert.equal(fs.existsSync(path.join(repo, ".planning")), false);
    learn(repo, BUG, "2026-12-30");
    learn(repo, { ...other(2), lesson: "quiet", rule: "Q." }, "2026-12-30");
    fs.writeFileSync(file("rules/quiet.md"), `rule: Q.\nbugs: ${idOf("assert 2")}\nstatus: off\nreason: no\n`);
    assert.deepEqual(listLessons(repo), [
      "1 bug (0 after the planner had it) | outside-calls-can-fail | Any outside call can fail, also a lookup.",
    ]);
  });
});

// Whatever is learned, in whatever order, repeats included: no saved bug file changes, every
// lesson's count is the number of distinct tests learned for it, and the check passes.
test("R18: saved bug files never change, over many learning orders", () => {
  let seed = 7;
  const roll = (n) => (seed = (seed * 48271) % 2147483647) % n;
  const taught = new Map();
  const saved = new Map();
  for (let step = 0; step < 60; step += 1) {
    const lesson = `lesson-${roll(4)}`;
    const test_ = `assert ${roll(25)}`;
    const isNew = !taught.has(lesson);
    learn(repo, { ...BUG, lesson, rule: isNew ? `Rule ${lesson}.` : undefined, test: test_ }, "2026-12-30");
    taught.set(lesson, (taught.get(lesson) ?? new Set()).add(test_));
    for (const name of bugs()) {
      const text = read(`bugs/${name}`);
      assert.equal(text, saved.get(name) ?? text, `${name} changed at step ${step}`);
      saved.set(name, text);
    }
  }
  for (const [lesson, tests] of taught) {
    const ids = read(`rules/${lesson}.md`).match(/^bugs: (.*)$/m)[1].split(", ");
    assert.equal(ids.length, tests.size, lesson);
  }
  assert.deepEqual(checkLessons(repo), []);
});
