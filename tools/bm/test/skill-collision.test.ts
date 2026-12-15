// A6: a framework skill name already present in `<project>/.agents/skills/` stops
// `init` with `exit 6` (`duplicate`) before writing, unless `--overwrite` (R6).
//
// The scanned root is `.agents/skills/` — where `pi` discovers project skills — and
// identity comes from frontmatter `name`, never from the directory name.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { EXIT_CODES } from '../util.ts';
import {
  EXPECTED_INSTALLED,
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

const FRAMEWORK_SKILL = 'brainstorming';
const PROJECT_SKILLS = '.agents/skills';

function skillFile(project: string, dir: string, name: string): string {
  const abs = path.join(project, PROJECT_SKILLS, dir, 'SKILL.md');
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, `---\nname: ${name}\ndescription: local copy\n---\n\n# local\n`);
  return abs;
}

test('duplicate: a matching project skill name stops init with exit 6 and writes nothing', () => {
  const root = tempDir('skill-collision');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    // Identity is the frontmatter name, not the directory name.
    const local = skillFile(project, 'a-local-directory', FRAMEWORK_SKILL);
    const before = hashTree(project);

    const run = runCli(repoArgs('init', project, framework.repo), cliEnv(makeHome(root)));

    assert.equal(run.code, EXIT_CODES.duplicate, run.stdout);
    assert.match(run.stdout, /^error \(duplicate\): /m);
    assert.match(run.stdout, new RegExp(`duplicate skill name ${FRAMEWORK_SKILL}: `));
    assert.ok(run.stdout.includes(local), 'the duplicate line names the project copy');
    assert.deepEqual(hashTree(project), before, 'nothing was written before the stop');
    assert.equal(fs.existsSync(path.join(project, '.planning')), false);
  } finally {
    cleanup(root);
  }
});

test('duplicate: --overwrite proceeds and the two skills stay separate files', () => {
  const root = tempDir('skill-overwrite');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    const local = skillFile(project, 'a-local-directory', FRAMEWORK_SKILL);
    const localBytes = fs.readFileSync(local, 'utf8');

    const run = runCli(repoArgs('init', project, framework.repo, ['--overwrite']), cliEnv(makeHome(root)));

    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /^init: \d+ links, /m);
    // R6 is a name collision only: the framework skill lands under
    // `.planning/orch/skills/`, so the project's own file is never touched.
    assert.ok(
      EXPECTED_INSTALLED.some((rel) => rel.startsWith(`.planning/orch/skills/${FRAMEWORK_SKILL}/`)),
    );
    assert.equal(fs.readFileSync(local, 'utf8'), localBytes);
  } finally {
    cleanup(root);
  }
});

test('duplicate: an unrelated project skill name never blocks the run', () => {
  const root = tempDir('skill-unrelated');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    skillFile(project, 'deploy-pipeline', 'deploy-pipeline');

    const run = runCli(repoArgs('init', project, framework.repo), cliEnv(makeHome(root)));

    assert.equal(run.code, 0, run.stdout);
    assert.doesNotMatch(run.stdout, /duplicate skill name/);
  } finally {
    cleanup(root);
  }
});
