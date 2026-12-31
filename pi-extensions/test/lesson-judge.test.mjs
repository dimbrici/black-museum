// After a merge, each bug the review proved is saved with no lesson, and a judge says whether it
// is a real problem. Real files and a real Git repository; only the model is faked.

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { checkLessons, learn, listLessons, notInLessons } from "../lib/lessons.ts";
import { down, files, judge, merged, put, read, repo, run, setup, skip, teardown } from "./lesson-judge-repo.mjs";

beforeEach(setup);
afterEach(teardown);

describe("after a merge", { skip }, () => {
  test("a proven bug is saved with no lesson and waits, once the judge calls it real", async () => {
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    const notes = await run(ask);
    const [bug] = files("bugs");
    const id = bug.slice(0, -3);
    assert.match(read(`bugs/${bug}`), /should have: add takes three numbers \(sum\)\ndid: its test failed: 1 failed\nfix: merged in [0-9a-f]{7} \(T1\)\nin the plan: unknown\nplanner had the lesson: none\n/);
    assert.ok(read(`bugs/${bug}`).includes("assert add(1, 2, 3) == 6  # sum"), "the test itself is kept");
    assert.match(read(`verdicts/${bug}`), /^<!-- markdownlint-disable -->\n[^]*\nverdict: real\nwhy: because of this\nmodel: fake\/judge-1\nplan: yes\nplan why: the plan says nothing of it\ndate: 2026-12-30\n/);
    assert.match(read("index.md"), new RegExp(`## Waiting for a lesson\\n\\n${id} \\(judged real\\)\\n`));
    assert.deepEqual(files("rules"), []);
    assert.deepEqual(checkLessons(repo), []);
    assert.equal(notes.join("\n"), "lessons: 1 new bug saved; the judge passed 1 on to become a lesson and kept 0 aside.");
    assert.deepEqual(prompts[0].route, { provider: "fake", model: "judge-1", thinking: "high" });
  });

  for (const [answers, waiting] of [[["wrong", "real"], 1], [["wrong", "wrong"], 0]]) {
    test(`one test behind two sentences is one bug, judged on both: ${answers}`, async () => {
      merged("T1", ["sum"]);
      const record = JSON.parse(fs.readFileSync(path.join(repo, ".planning/ledger/T1.checks.json"), "utf8"));
      record.review.failed.push({ ...record.review.failed[0], quote: "a second sentence" });
      put(".planning/ledger/T1.checks.json", JSON.stringify(record));
      const { ask, prompts } = judge((i) => answers[i]);
      await run(ask);
      assert.ok(prompts[0].prompt.includes("> a second sentence"));
      assert.equal(files("bugs").length, 1);
      assert.deepEqual(notInLessons(repo), { waiting, rejected: 1 - waiting });
    });
  }

  test("a model that cannot be reached is asked once, not once for each package waiting", async () => {
    merged("T1", ["a"]);
    merged("T2", ["b"]);
    let asked = 0;
    const notes = await run(async () => {
      asked += 1;
      throw new Error("spawn pi ENOENT");
    });
    assert.equal(asked, 1);
    assert.equal(notes.length, 1);
    assert.equal(files("bugs").length, 2);
  });

  test("one unreadable record does not stop the others", async () => {
    merged("T1", ["sum"]);
    merged("A0", ["zero"]);
    put(".planning/ledger/A0.checks.json", '{"review": ');
    const notes = await run(judge().ask);
    assert.equal(files("bugs").length, 1);
    assert.match(notes.join("\n"), /A0/);
  });

  test("another run that judged the same bug first is not a failure", async () => {
    merged("T1", ["sum"]);
    const other = judge().ask;
    const notes = await run(async (route, prompt) => {
      await run(other);
      return other(route, prompt);
    });
    assert.doesNotMatch(notes.join("\n"), /not judged/);
  });

  test("one test in two packages is judged once, on both sentences", async () => {
    merged("T1", ["sum"]);
    merged("T2", ["sum"]);
    const record = JSON.parse(fs.readFileSync(path.join(repo, ".planning/ledger/T2.checks.json"), "utf8"));
    record.review.failed[0].quote = "the second package's sentence";
    put(".planning/ledger/T2.checks.json", JSON.stringify(record));
    const { ask, prompts } = judge((i) => ["wrong", "real"][i]);
    await run(ask);
    assert.equal(prompts.length, 1);
    assert.ok(prompts[0].prompt.includes("the second package's sentence"));
    assert.deepEqual(notInLessons(repo), { waiting: 1, rejected: 0 });
  });

  test("when the first package of a bug cannot be judged, the next one with it is asked", async () => {
    merged("T1", ["sum"]);
    merged("T2", ["sum"]);
    fs.rmSync(path.join(repo, ".planning/ledger/T1.request.json"));
    const { ask, prompts } = judge();
    await run(ask);
    assert.equal(prompts.length, 1);
    assert.equal(files("verdicts").length, 1);
  });

  test("a real bug that no plan would have prevented is kept aside with the reason, not passed on", async () => {
    merged("T1", ["sum"]);
    const { ask, prompts } = judge(() => "real", () => "no");
    const notes = await run(ask);
    const id = files("bugs")[0].slice(0, -3);
    assert.ok(prompts[0].prompt.includes("add three numbers (plan of T1)"), "the judge reads the plan");
    assert.match(read("index.md"), new RegExp(`## Real, but a better plan would not have prevented it\\n\\n${id} \\| the plan says nothing of it\\n`));
    assert.doesNotMatch(read("index.md"), /Waiting|Rejected/);
    assert.deepEqual(notInLessons(repo), { waiting: 0, rejected: 1 });
    assert.match(notes.join("\n"), /passed 0 on to become a lesson and kept 1 aside/);
    const file = `.planning/lessons/verdicts/${files("verdicts")[0]}`;
    put(file, fs.readFileSync(path.join(repo, file), "utf8").replace("plan: no", "plan: yes"));
    assert.deepEqual(notInLessons(repo), { waiting: 1, rejected: 0 });
    put(file, fs.readFileSync(path.join(repo, file), "utf8").replace("plan: yes", "plan: perhaps"));
    assert.match(checkLessons(repo).join("\n"), /plan must be yes or no/);
  });

  test("one bug on two sentences passes when either is real and a plan could have prevented it", async () => {
    merged("T1", ["sum"]);
    const record = JSON.parse(fs.readFileSync(path.join(repo, ".planning/ledger/T1.checks.json"), "utf8"));
    record.review.failed.push({ ...record.review.failed[0], quote: "a second sentence" });
    put(".planning/ledger/T1.checks.json", JSON.stringify(record));
    await run(judge(() => "real", (i) => ["no", "yes"][i]).ask);
    assert.deepEqual(notInLessons(repo), { waiting: 1, rejected: 0 });
  });

  test("a real verdict without the plan answer records nothing", async () => {
    merged("T1", ["sum"]);
    const notes = await run(async () => '{"verdicts": [{"finding": 1, "verdict": "real", "why": "x"}]}');
    assert.deepEqual(files("verdicts"), []);
    assert.match(notes.join("\n"), /does not say whether a better plan/);
  });

  test("a bug carried over from a replaced package is judged against the plan its code was written from", async () => {
    merged("T1", ["sum"], { integrated: false });
    merged("T2", ["zero"]);
    const record = (id) => JSON.parse(fs.readFileSync(path.join(repo, `.planning/ledger/${id}.checks.json`), "utf8"));
    const both = record("T2");
    both.review.failed.unshift(record("T1").review.failed[0]);
    put(".planning/ledger/T2.checks.json", JSON.stringify(both));
    fs.appendFileSync(path.join(repo, ".planning/ledger/T2.package.yaml"), "replaces: T1\n");
    const { ask, prompts } = judge();
    await run(ask);
    const { prompt } = prompts[0];
    assert.match(prompt, /## Plan of T1[^]*add three numbers \(plan of T1\)[^]*## Plan of T2/);
    assert.match(prompt, /## Finding 1\n\nPlan: T1\n[^]*## Finding 2\n\nPlan: T2\n/);
  });

  test("a hand edit of a verdict reaches the index on the next run", async () => {
    merged("T1", ["sum"]);
    await run(judge(() => "real", () => "no").ask);
    const file = `.planning/lessons/verdicts/${files("verdicts")[0]}`;
    put(file, fs.readFileSync(path.join(repo, file), "utf8").replace("plan: no", "plan: yes"));
    await run(judge().ask);
    assert.match(read("index.md"), /## Waiting for a lesson/);
    assert.doesNotMatch(read("index.md"), /would not have prevented/);
  });

  test("the plan answer may be written Yes or as true", async () => {
    merged("T1", ["a", "b"]);
    await run(judge(() => "real", (i) => ["Yes", true][i]).ask);
    assert.deepEqual(notInLessons(repo), { waiting: 2, rejected: 0 });
  });

  for (const verdict of ["wrong", "far-fetched"]) {
    test(`a bug the judge calls ${verdict} is kept and listed as rejected with the reason`, async () => {
      merged("T1", ["sum"]);
      await run(judge(() => verdict).ask);
      const id = files("bugs")[0].slice(0, -3);
      assert.match(read("index.md"), new RegExp(`## Rejected by the judge\\n\\n${id} \\| ${verdict} \\| because of this\\n`));
      assert.doesNotMatch(read("index.md"), /Waiting/);
      assert.deepEqual(notInLessons(repo), { waiting: 0, rejected: 1 });
    });
  }

  test("a person can overrule the judge by editing the verdict file", async () => {
    merged("T1", ["sum"]);
    await run(judge(() => "wrong").ask);
    const file = `.planning/lessons/verdicts/${files("verdicts")[0]}`;
    put(file, fs.readFileSync(path.join(repo, file), "utf8").replace("verdict: wrong", "verdict: real"));
    assert.deepEqual(notInLessons(repo), { waiting: 1, rejected: 0 });
    put(file, "verdict: maybe\n");
    assert.match(checkLessons(repo).join("\n"), /verdict must be one of real, far-fetched, wrong/);
  });

  test("when the judge cannot be asked, the bug waits unjudged and is tried again", async () => {
    merged("T1", ["sum"]);
    const notes = await run(down);
    assert.match(notes.join("\n"), /not judged.*the model is not there/s);
    const [bug] = files("bugs");
    const before = read(`bugs/${bug}`);
    assert.deepEqual(files("verdicts"), []);
    assert.match(read("index.md"), /## Waiting for a lesson\n\nB[0-9a-f-]+\n/);
    await run(judge().ask, "2027-01-02");
    assert.deepEqual(files("bugs"), [bug]);
    assert.equal(read(`bugs/${bug}`), before);
    assert.equal(files("verdicts").length, 1);
  });

  for (const [name, answer] of [
    ["not JSON", "I think it is real."],
    ["a missing finding", '{"verdicts": []}'],
    ["an unknown word", '{"verdicts": [{"finding": 1, "verdict": "yes", "why": "x"}]}'],
  ]) {
    test(`an answer with ${name} records no verdict`, async () => {
      merged("T1", ["sum"]);
      const notes = await run(async () => answer);
      assert.deepEqual(files("verdicts"), []);
      assert.match(notes.join("\n"), /not judged/);
    });
  }

  test("without a judge in models.yaml the bug is saved and the note says what to add", async () => {
    put(".planning/orch/roles/models.yaml", "planning:\n  provider: a\n  model: b\n");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    const notes = await run(ask);
    assert.equal(files("bugs").length, 1);
    assert.equal(prompts.length, 0);
    assert.match(notes.join("\n"), /assigns no judge/);
  });

  test("a command that names no test file is the test by itself", async () => {
    merged("T1", ["sum"], { extra: { run: 'python3 -c "from calc import add; assert add(1, 2, 3) == 6"' } });
    await run(judge().ask);
    assert.match(read(`bugs/${files("bugs")[0]}`), /```text\nrun: python3 -c "from calc import add; assert add\(1, 2, 3\) == 6"\n```/);
  });

  test("a package that has not merged, and a failure recorded before this step existed, save nothing", async () => {
    merged("T1", ["sum"], { integrated: false });
    merged("T2", ["old"], { extra: { failed_at: undefined, printed: undefined } });
    const { ask, prompts } = judge();
    assert.deepEqual(await run(ask), []);
    assert.deepEqual(files("bugs"), []);
    assert.equal(prompts.length, 0);
  });

  test("one question per package, and none for a bug that has its verdict", async () => {
    merged("T1", ["sum", "order"]);
    merged("T2", ["sum", "zero"]);
    const { ask, prompts } = judge();
    await run(ask);
    assert.equal(files("bugs").length, 3, "the same test is the same bug");
    assert.deepEqual(prompts.map(({ prompt }) => prompt.match(/^## Finding/gm).length), [2, 1]);
    assert.deepEqual(await run(ask), []);
    assert.equal(prompts.length, 2);
  });

  test("a rejected bug that a person teaches a lesson with is listed under the lesson", async () => {
    merged("T1", ["sum"]);
    await run(judge(() => "wrong").ask);
    const test_ = read(`bugs/${files("bugs")[0]}`).split("```text\n")[1].split("\n```")[0];
    learn(repo, { lesson: "three", rule: "Take three.", should_have: "x", did: "y", test: test_ }, "2026-12-31");
    assert.equal(files("bugs").length, 1);
    assert.match(listLessons(repo)[0], /^1 bug .*three/);
    assert.doesNotMatch(read("index.md"), /Rejected/);
  });

  test("the store being unwritable is a note, never an error", async () => {
    merged("T1", ["sum"]);
    put(".planning/lessons", "a file where the folder should be\n");
    const notes = await run(judge().ask);
    assert.match(notes.join("\n"), /^lessons: /);
  });
});
