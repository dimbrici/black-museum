// After a merge, each bug the review proved is saved with no lesson, and a judge says whether it
// is a real problem. Real files and a real Git repository; only the model is faked.

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, test } from "node:test";
import { collect } from "../lib/lesson-judge.ts";
import { checkLessons, learn, listLessons, notInLessons } from "../lib/lessons.ts";
import { forAllAsync, gen } from "./property.mjs";

const HELPERS = fileURLToPath(new URL("../../framework/helpers", import.meta.url));
const skip = spawnSync("python3", ["-c", "import yaml"]).status !== 0 ? "UNVERIFIED: needs python3 with PyYAML" : false;

const JUDGE = "judge:\n  provider: fake\n  model: judge-1\n  thinking: high\n  family: a\n";

let repo;
const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" }).trim();
const put = (file, text) => {
  fs.mkdirSync(path.dirname(path.join(repo, file)), { recursive: true });
  fs.writeFileSync(path.join(repo, file), text);
};
const read = (file) => fs.readFileSync(path.join(repo, ".planning/lessons", file), "utf8");
const files = (folder) => {
  const dir = path.join(repo, ".planning/lessons", folder);
  return fs.existsSync(dir) ? fs.readdirSync(dir).sort() : [];
};
const commit = (message) => {
  git("add", "-A", "--", ".", ":!.planning");
  git("commit", "-qm", message, "--allow-empty", "--no-verify");
  return git("rev-parse", "HEAD");
};

beforeEach(() => {
  repo = fs.mkdtempSync(path.join(os.tmpdir(), "judge-"));
  git("init", "-q", "-b", "main");
  git("config", "user.name", "t");
  git("config", "user.email", "t@example.com");
  put("calc.py", "def add(a, b):\n    return a + b\n");
  commit("base");
  for (const file of ["routing_lookup.py"]) put(`.planning/orch/roles/${file}`, fs.readFileSync(path.join(HELPERS, file), "utf8"));
  put(".planning/orch/roles/models.yaml", JUDGE);
});
afterEach(() => fs.rmSync(repo, { recursive: true, force: true }));

/** A package whose review failed on one case per name, and was then merged. */
function merged(id, names, { integrated = true, extra = {} } = {}) {
  const base = git("rev-parse", "HEAD");
  git("checkout", "-qb", `pkg/${id}`);
  put("calc.py", `def add(a, b, c=0):\n    return a + b  # ${id}\n`);
  const failedAt = commit(`${id} first try`);
  put("calc.py", `def add(a, b, c=0):\n    return a + b + c  # ${id}\n`);
  commit(`${id} fix`);
  git("checkout", "-q", "main");
  git("merge", "-q", "--no-ff", "--no-edit", `pkg/${id}`);
  const folder = path.join(repo, ".planning/reports", `${id}_review.md.cases`);
  const failed = names.map((name) => {
    put(`.planning/reports/${id}_review.md.cases/test_${name}.py`, `from calc import add\ndef test_${name}():\n    assert add(1, 2, 3) == 6  # ${name}\n`);
    return { folder, claim: "C1", quote: `add takes\nthree numbers (${name})`, run: `python3 -m pytest -q review_cases/test_${name}.py`, failed_at: failedAt, printed: "    E   assert 3 == 6\n    1 failed", ...extra };
  });
  put(`.planning/ledger/${id}.checks.json`, JSON.stringify({ review: { commit: failedAt, result: "PASS", failed } }));
  put(`.planning/ledger/${id}.request.json`, JSON.stringify([`Make add take three numbers. (${id})`]));
  put(`.planning/ledger/${id}.md`, `## READY\nbase: main at ${base.slice(0, 7)}\n${integrated ? `## INTEGRATED\nscope: pkg/${id} -> main\ncommit: ${git("rev-parse", "HEAD")}\n` : ""}`);
}

/** A judge that answers every finding of a prompt with the next words of `plan`. */
function judge(plan = () => "real") {
  const prompts = [];
  const ask = async (route, prompt) => {
    prompts.push({ route, prompt });
    const count = prompt.match(/^## Finding \d+$/gm).length;
    return JSON.stringify({ verdicts: Array.from({ length: count }, (_, i) => ({ finding: i + 1, verdict: plan(i), why: "because\nof this" })) });
  };
  return { ask, prompts };
}
const ANSWERS = ["real", "wrong", "far-fetched", "down", "nonsense"];
const down = async () => {
  throw new Error("the model is not there");
};
const run = (ask, date = "2026-12-30") => collect(repo, { ask, date });

describe("after a merge", { skip }, () => {
  test("a proven bug is saved with no lesson and waits, once the judge calls it real", async () => {
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    const notes = await run(ask);
    const [bug] = files("bugs");
    const id = bug.slice(0, -3);
    assert.match(read(`bugs/${bug}`), /should have: add takes three numbers \(sum\)\ndid: its test failed: 1 failed\nfix: merged in [0-9a-f]{7} \(T1\)\nin the plan: unknown\nplanner had the lesson: none\n/);
    assert.ok(read(`bugs/${bug}`).includes("assert add(1, 2, 3) == 6  # sum"), "the test itself is kept");
    assert.match(read(`verdicts/${bug}`), /^<!-- markdownlint-disable -->\n[^]*\nverdict: real\nwhy: because of this\nmodel: fake\/judge-1\ndate: 2026-12-30\n/);
    assert.match(read("index.md"), new RegExp(`## Waiting for a lesson\\n\\n${id} \\(judged real\\)\\n`));
    assert.deepEqual(files("rules"), []);
    assert.deepEqual(checkLessons(repo), []);
    assert.equal(notes.join("\n"), "lessons: 1 new bug saved; the judge called 1 real and rejected 0.");
    assert.deepEqual(prompts[0].route, { provider: "fake", model: "judge-1", thinking: "high" });
  });

  test("the judge reads the request, the code as it was reviewed, the sentence, the test and its output", async () => {
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    const { prompt } = prompts[0];
    for (const part of ["Make add take three numbers. (T1)", "return a + b  # T1", "> add takes\n> three numbers (sum)", "def test_sum():", "assert 3 == 6", "far-fetched"]) {
      assert.ok(prompt.includes(part), part);
    }
    assert.ok(!prompt.includes("return a + b + c"), "not the fixed code");
  });

  test("a small program is shown whole, as in the test of the judge: unchanged files too, no tests", async () => {
    put("store.py", "SAVED = []\n");
    put("README.md", "# calc\n");
    put("tests/test_old.py", "OLD_TEST = 1\n");
    put("package-lock.json", '{"LOCKED": 1}\n');
    commit("more of the program");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    const { prompt } = prompts[0];
    assert.ok(prompt.includes("SAVED = []") && prompt.includes("# calc"));
    assert.ok(!prompt.includes("OLD_TEST") && !prompt.includes("LOCKED"));
    assert.doesNotMatch(prompt, /more files? (is|are) not shown/);
  });

  test("a large program is filled up to the limit: changed files first, then the ones connected to them", async () => {
    for (let i = 0; i < 4; i += 1) put(`aaa_big${i}.py`, `FILLER_${i} = "${"x".repeat(60_000)}"\n`);
    put("zzz_user.py", "from calc import add  # USES_CALC\n");
    commit("a large program");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    const { prompt } = prompts[0];
    assert.ok(prompt.length < 220_000, `${prompt.length}`);
    assert.ok(prompt.indexOf("## calc.py") < prompt.indexOf("## zzz_user.py"));
    assert.ok(prompt.indexOf("## zzz_user.py") < prompt.indexOf("## aaa_big0.py"));
    assert.match(prompt, /1 more file is not shown/);
  });

  test("the judge reads the reviewer's Python test without its comments, and the bug file keeps them", async () => {
    merged("T1", ["sum"]);
    put(".planning/reports/T1_review.md.cases/test_sum.py", 'from calc import add\ndef test_sum():\n    """ARGUMENT for the judge"""\n    assert add(1, 2, 3) == 6  # PERSUADE\n');
    const { ask, prompts } = judge();
    await run(ask);
    assert.ok(prompts[0].prompt.includes("assert add(1, 2, 3) == 6"));
    assert.doesNotMatch(prompts[0].prompt, /ARGUMENT|PERSUADE/);
    assert.match(read(`bugs/${files("bugs")[0]}`), /ARGUMENT[^]*PERSUADE/);
  });

  test("a file name outside ASCII still shows its code", async () => {
    put("café.py", "ACCENT = 1\n");
    commit("accent");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    assert.ok(prompts[0].prompt.includes("ACCENT = 1"));
    assert.doesNotMatch(prompts[0].prompt, /removed by the change/);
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

  test("a changed lock file does not push the changed code out", async () => {
    git("checkout", "-qb", "pkg/T1");
    put("package-lock.json", `{"LOCKED": "${"x".repeat(250_000)}"}\n`);
    put("src/a.py", "CHANGED_SOURCE = 1\n");
    const failedAt = commit("try");
    git("checkout", "-q", "main");
    merged("T2", ["sum"]);
    const record = JSON.parse(fs.readFileSync(path.join(repo, ".planning/ledger/T2.checks.json"), "utf8"));
    record.review.failed[0].failed_at = failedAt;
    put(".planning/ledger/T2.checks.json", JSON.stringify(record));
    const { ask, prompts } = judge();
    await run(ask);
    assert.ok(prompts[0].prompt.includes("CHANGED_SOURCE"));
    assert.ok(!prompts[0].prompt.includes("LOCKED"));
  });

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

  test("a file name with a quote, a backslash or a tab still shows its code", async () => {
    put('od"d.py', "ODD_QUOTE = 1\n");
    put("back\\sl\tash.py", "ODD_TAB = 1\n");
    commit("odd names");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    assert.ok(prompts[0].prompt.includes("ODD_QUOTE") && prompts[0].prompt.includes("ODD_TAB"));
  });

  test("a submodule does not switch the size limit off", async () => {
    git("update-index", "--add", "--cacheinfo", `160000,${git("rev-parse", "HEAD")},aaa_module`);
    for (let i = 0; i < 4; i += 1) put(`big${i}.py`, `FILLER = "${"x".repeat(90_000)}"\n`);
    git("add", "big0.py", "big1.py", "big2.py", "big3.py");
    git("commit", "-qm", "module", "--no-verify");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    assert.ok(prompts[0].prompt.length < 220_000, `${prompts[0].prompt.length}`);
  });

  test("binary files and dependency lists take no room", async () => {
    put("assets/logo.png", `\0${"p".repeat(199_000)}`);
    put("go.sum", "SUMS ".repeat(40_000));
    put("main.py", "MAIN_SOURCE = 1\n");
    commit("assets");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    assert.ok(prompts[0].prompt.includes("MAIN_SOURCE"));
    assert.ok(!prompts[0].prompt.includes("SUMS"));
  });

  test("source whose name only looks like a test is shown", async () => {
    put("openapi_spec.py", "SPEC_SOURCE = 1\n");
    put("ab_test.py", "AB_SOURCE = 1\n");
    put("app.test.ts", "A_TEST = 1\n");
    commit("names");
    merged("T1", ["sum"]);
    const { ask, prompts } = judge();
    await run(ask);
    const { prompt } = prompts[0];
    assert.ok(prompt.includes("SPEC_SOURCE") && prompt.includes("AB_SOURCE"));
    assert.ok(!prompt.includes("A_TEST"));
  });

  test("a line range in `at` does not invent a removed file", async () => {
    merged("T1", ["sum"], { extra: { at: "calc.py:1-2" } });
    const { ask, prompts } = judge();
    await run(ask);
    assert.doesNotMatch(prompts[0].prompt, /removed by the change/);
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

  // R19 (docs/SPEC.md).
  test("property: whatever the judge does, run after run, no bug and no verdict is removed or rewritten", async () => {
    merged("T1", ["a", "b"]);
    merged("T2", ["c"]);
    const snapshot = () => Object.fromEntries(["bugs", "verdicts"].flatMap((folder) => files(folder).map((file) => [`${folder}/${file}`, read(`${folder}/${file}`)])));
    await forAllAsync(
      (rand) => [gen.pick(ANSWERS)(rand), ...gen.array(gen.pick(ANSWERS), 4)(rand)],
      async (answers) => {
        fs.rmSync(path.join(repo, ".planning/lessons"), { recursive: true, force: true });
        let kept = {};
        for (const answer of answers) {
          const ask = answer === "down" ? down : answer === "nonsense" ? async () => "?" : judge(() => answer).ask;
          await run(ask);
          const now = snapshot();
          for (const [file, text] of Object.entries(kept)) assert.equal(now[file], text, file);
          kept = now;
          assert.equal(files("bugs").length, 3);
        }
      },
      { runs: 15 },
    );
  });
});
