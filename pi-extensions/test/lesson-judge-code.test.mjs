// What the judge is shown: the program as it was when the review failed, within a size limit.

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { commit, files, git, judge, merged, put, read, repo, run, setup, skip, teardown } from "./lesson-judge-repo.mjs";

beforeEach(setup);
afterEach(teardown);

describe("what the judge is shown", { skip }, () => {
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
});
