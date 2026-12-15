// A8: `init` writes nothing into the project's extensions root (R8).
//
// Extensions stay machine-home-scoped, and only `bm update` writes them. `init` must
// not create, modify, or remove anything under `<project>/.pi/`.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import {
  cleanup,
  cliEnv,
  hashTree,
  makeFrameworkRepo,
  makeHome,
  makeRepoProject,
  repoArgs,
  runCli,
  tempDir,
} from './fixture.ts';

test('extensions: init writes nothing into the project extensions root', () => {
  const root = tempDir('extensions-boundary');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    const home = makeHome(root);
    const projectExtensions = path.join(project, '.pi');
    fs.mkdirSync(path.join(projectExtensions, 'extensions'), { recursive: true });
    fs.writeFileSync(path.join(projectExtensions, 'extensions', 'local.ts'), 'export {};\n');
    const before = hashTree(projectExtensions);

    const run = runCli(repoArgs('init', project, framework.repo), cliEnv(home));
    assert.equal(run.code, 0, run.stdout);

    assert.deepEqual(hashTree(projectExtensions), before, 'the project extensions root is untouched');
    assert.ok(fs.existsSync(path.join(home, '.pi/agent/extensions/alpha/index.ts')), 'the machine got them from update');
  } finally {
    cleanup(root);
  }
});
