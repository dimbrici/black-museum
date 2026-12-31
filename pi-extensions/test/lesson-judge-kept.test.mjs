// R19 (docs/SPEC.md): whatever the judge does, no bug and no verdict is removed or rewritten.

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { ANSWERS, down, files, judge, merged, read, repo, run, setup, skip, teardown } from "./lesson-judge-repo.mjs";
import { forAllAsync, gen } from "./property.mjs";

beforeEach(setup);
afterEach(teardown);

describe("a judged bug is kept", { skip }, () => {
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
