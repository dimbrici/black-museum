// A9: the runtime floor and the installed delivery form.
//
// `node >= 22` is the user floor, because the released CLI is bundled JS. An older
// runtime exits 3 (`prerequisite`) naming the upgrade.

import assert from 'node:assert/strict';
import * as path from 'node:path';
import test from 'node:test';
import { checkNodeFloor } from '../repo.ts';
import {
  cleanup,
  cliEnv,
  makeFrameworkRepo,
  makeHome,
  makeRepoProject,
  repoArgs,
  runCli,
  tempDir,
} from './fixture.ts';

test('node floor: a runtime below 22 is refused with exit 3 and an upgrade message', () => {
  const root = tempDir('node-floor');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    // The floor check reads process.versions.node, which a test cannot fake, so the
    // boundary is asserted on the exported predicate the verbs use.
    for (const version of ['20.18.0', '18.20.4', '0.10.48']) {
      assert.throws(
        () => checkNodeFloor(version, () => {}),
        (error: unknown) => {
          assert.ok(error instanceof Error);
          assert.equal((error as { kind?: string }).kind, 'prerequisite');
          assert.match(error.message, /node >= 22/);
          assert.match(error.message, /upgrade/);
          return true;
        },
        `${version} must be refused`,
      );
    }
    for (const version of ['22.0.0', '24.0.0', '26.8.2']) {
      assert.doesNotThrow(() => checkNodeFloor(version, () => {}), `${version} must pass`);
    }

    // And the floor is checked before anything is written.
    const run = runCli(repoArgs('init', project, framework.repo), cliEnv(makeHome(root)));
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /^prerequisite node: /m);
  } finally {
    cleanup(root);
  }
});
