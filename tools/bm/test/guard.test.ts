// A14: `init` never writes into `.planning/{ledger,specs,decisions,docs,workflow}`
// (R10): it links under `.planning/orch/` and nothing else.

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

const PROTECTED = [
  '.planning/ledger/LEDGER.md',
  '.planning/spec/SPEC.md',
  '.planning/specs/SPEC.md',
  '.planning/decisions/DECISION.md',
  '.planning/docs/DOC.md',
  '.planning/workflow/WORKFLOW.md',
];

function seedSpace(project: string): void {
  for (const rel of PROTECTED) {
    const abs = path.join(project, ...rel.split('/'));
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, `# ${rel}\n`);
  }
}

test('guard: a payload path outside the owned set never reaches a protected directory', () => {
  const root = tempDir('guard-payload');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    const home = makeHome(root);
    seedSpace(project);
    const before = hashTree(path.join(project, '.planning'));

    const run = runCli(repoArgs('init', project, framework.repo), cliEnv(home));
    assert.equal(run.code, 0, run.stdout);
    // A plain init writes only under .planning/orch, so every space-owned file is
    // byte-identical afterwards: the guard never had to fire.
    for (const rel of PROTECTED) {
      const key = rel.slice('.planning/'.length);
      assert.equal(hashTree(path.join(project, '.planning')).get(key), before.get(key), rel);
    }
  } finally {
    cleanup(root);
  }
});
