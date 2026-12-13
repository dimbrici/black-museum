// A2: `--dry-run` computes and prints the whole plan — writes, retirements,
// claims, collisions, routing drift — and writes nothing at all (no unprinted
// fallback amendment; R4).

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import test from 'node:test';
import { EXIT_CODES } from '../util.ts';
import {
  INIT_RECORD,
  ROUTING_FILE,
  cleanup,
  cliEnv,
  hashTree,
  makeFrameworkRepo,
  makeRepoProject,
  repoArgs,
  runCli,
  tempDir,
  writeFrameworkFile,
} from './fixture.ts';

test('dry-run: a fresh init prints the complete plan and writes nothing', () => {
  const root = tempDir('dry-run-fresh');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    const before = hashTree(project);

    const run = runCli(repoArgs('init', project, framework.repo, ['--dry-run']), cliEnv(os.tmpdir()));
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /^dry-run: wrote nothing$/m);
    assert.match(run.stdout, /^write: .planning\/orch\/roles\/orchestrator\.md$/m);
    assert.match(run.stdout, /^seed routing: create \(seed-only\): /m);
    assert.match(run.stdout, /^plan: 12 write, 0 retire, 0 claim, 0 collision, 0 kept, routing ok$/m);
    assert.equal(run.stdout.includes('guidance:'), false, 'a dry run states no invocation guidance');

    assert.deepEqual(hashTree(project), before, 'a dry run leaves the project byte-identical');
    assert.equal(fs.existsSync(path.join(project, INIT_RECORD)), false);
    assert.equal(fs.existsSync(path.join(project, ROUTING_FILE)), false);
  } finally {
    cleanup(root);
  }
});

test('dry-run: retirements, collisions, and kept extras are printed before any write', () => {
  const root = tempDir('dry-run-plan');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    assert.equal(runCli(repoArgs('init', project, framework.repo), cliEnv(os.tmpdir())).code, 0);

    // Upstream drops one path and adds another; the project grows an unrecorded
    // file that collides, plus a repo-authored extra the table does not declare.
    fs.rmSync(path.join(framework.repo, 'framework/skills/make-plan/SKILL.md'));
    writeFrameworkFile(framework.repo, 'framework/skills/make-plan/added.md', '# added\n');
    framework.commit('upstream drops one path and adds another');
    fs.writeFileSync(path.join(project, '.planning/orch/skills/make-plan/added.md'), '# mine\n');
    fs.writeFileSync(path.join(project, '.planning/orch/skills/make-plan/local-notes.md'), '# notes\n');
    const before = hashTree(project);

    const run = runCli(repoArgs('init', project, framework.repo, ['--dry-run']), cliEnv(os.tmpdir()));
    // The collision is a stop (exit 5), and the whole plan is printed before it.
    assert.equal(run.code, EXIT_CODES.foreign, run.stdout);
    assert.match(run.stdout, /^retire: .planning\/orch\/skills\/make-plan\/SKILL\.md$/m);
    assert.match(run.stdout, /^write: .planning\/orch\/skills\/make-plan\/added\.md$/m);
    assert.match(run.stdout, /^collision \(unrecorded\): .planning\/orch\/skills\/make-plan\/added\.md$/m);
    assert.match(run.stdout, /^keep \(repo-authored, untracked\): .planning\/orch\/skills\/make-plan\/local-notes\.md$/m);
    assert.match(run.stdout, /^error \(foreign\): /m);
    assert.deepEqual(hashTree(project), before, 'the plan is a preview, not a write');
  } finally {
    cleanup(root);
  }
});

test('dry-run: an unreadable record prints the claim line and still writes nothing', () => {
  const root = tempDir('dry-run-corrupt');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));
    assert.equal(runCli(repoArgs('init', project, framework.repo), cliEnv(os.tmpdir())).code, 0);
    fs.writeFileSync(path.join(project, INIT_RECORD), '{not json', 'utf8');
    fs.writeFileSync(path.join(project, '.planning/orch/roles/executor.md'), '# local edit\n');
    const before = hashTree(project);

    const run = runCli(repoArgs('init', project, framework.repo, ['--dry-run']), cliEnv(os.tmpdir()));
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /^claim \(unreadable record\): .*init-record\.json — /m);
    assert.match(run.stdout, /^write: .planning\/orch\/roles\/executor\.md$/m);
    assert.match(run.stdout, /^dry-run: wrote nothing$/m);
    assert.deepEqual(hashTree(project), before);
  } finally {
    cleanup(root);
  }
});
