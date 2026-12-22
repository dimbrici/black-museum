// A7: routing is seed-only and structural drift is reported, not repaired (R7).
//
// Seed-only: `models.yaml` is created once, never overwritten — not
// even under `--overwrite`. Drift: a YAML parse failure, a top-level document that
// is not a `role -> mapping`, and a framework-declared role the file does not
// declare each print drift lines and exit 4, on `init` and on repo `check`.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { EXIT_CODES } from '../util.ts';
import {
  ROUTING_FILE,
  cleanup,
  cliEnv,
  makeFrameworkRepo,
  makeHome,
  makeRepoProject,
  repoArgs,
  runCli,
  tempDir,
  writeFrameworkFile,
} from './fixture.ts';

const ROLE_MISSING = 'planning:\n  provider: fixture\n  model: local-model\n';
const PARSE_FAILURE = 'planning: [unclosed\n';
const NOT_A_MAPPING = '- planning\n- implementation\n';

function initProject(root: string): {
  project: string;
  frameworkRepo: string;
  commit: (message: string) => string;
  env: Record<string, string>;
} {
  const framework = makeFrameworkRepo(path.join(root, 'framework'));
  const project = makeRepoProject(path.join(root, 'project'));
  const env = cliEnv(makeHome(root));
  assert.equal(runCli(repoArgs('init', project, framework.repo), env).code, 0);
  return { project, frameworkRepo: framework.repo, commit: framework.commit, env };
}

function writeRouting(project: string, text: string): void {
  const abs = path.join(project, ROUTING_FILE);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, text);
}

test('routing: the seed is created once and never overwritten, even under --overwrite', () => {
  const root = tempDir('routing-seed');
  try {
    const { project, frameworkRepo, env } = initProject(root);
    const seedAbs = path.join(project, ROUTING_FILE);
    // A human edit the installer must preserve: seed-only means the file belongs to
    // the space that owns it, not to the payload.
    // Still a valid `role -> mapping`, so this run reports no drift and can succeed.
    const edited =
      'planning:\n  provider: human\n  model: human-choice\nimplementation:\n  provider: human\n  model: human-choice\n';
    writeRouting(project, edited);

    for (const extra of [[], ['--overwrite']]) {
      const run = runCli(repoArgs('init', project, frameworkRepo, extra), env);
      assert.equal(run.code, 0, run.stdout);
      assert.match(run.stdout, /^seed routing: kept, never overwritten: /m);
      assert.equal(fs.readFileSync(seedAbs, 'utf8'), edited, `seed kept under ${extra.join(' ') || 'no flag'}`);
    }
  } finally {
    cleanup(root);
  }
});

const DRIFT_CASES: Array<[string, string, RegExp]> = [
  ['a YAML parse failure', PARSE_FAILURE, /^routing drift \(shape\): /m],
  ['a top-level document that is not a role -> mapping', NOT_A_MAPPING, /^routing drift \(parse\): /m],
  ['a framework-declared role it does not declare', ROLE_MISSING, /^routing drift \(role-missing\): /m],
];

for (const [label, text, driftLine] of DRIFT_CASES) {
  test(`routing: ${label} prints drift lines and exits 4 on check`, () => {
    const root = tempDir('routing-drift-check');
    try {
      const { project, frameworkRepo, env } = initProject(root);
      writeRouting(project, text);

      const run = runCli(repoArgs('check', project, frameworkRepo), env);

      assert.equal(run.code, EXIT_CODES.drift, run.stdout);
      assert.match(run.stdout, driftLine);
      assert.match(run.stdout, /^check: fail/m);
    } finally {
      cleanup(root);
    }
  });

  test(`routing: ${label} prints drift lines, exits 4 on init, and still updates framework files`, () => {
    const root = tempDir('routing-drift-init');
    try {
      const { project, frameworkRepo, commit, env } = initProject(root);
      writeRouting(project, text);
      // A framework-owned file changes upstream, so "still updated" is observable.
      writeFrameworkFile(frameworkRepo, 'framework/roles/executor.md', '# executor v2\n');
      commit('executor v2');

      const run = runCli(repoArgs('init', project, frameworkRepo), env);

      assert.equal(run.code, EXIT_CODES.drift, run.stdout);
      assert.match(run.stdout, driftLine);
      assert.match(run.stdout, /^error \(drift\): /m);
      // R7 orders link-then-report: the links are made first, and they read the updated home.
      assert.equal(
        fs.readFileSync(path.join(project, '.planning/orch/roles/executor.md'), 'utf8'),
        '# executor v2\n',
      );
    } finally {
      cleanup(root);
    }
  });
}
