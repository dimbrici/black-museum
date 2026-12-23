// P2 tests: one inspection, then one plan built from it. The "installed" state is
// written directly from the payload with this file's own copy loop, so a bug in
// apply cannot make a broken inspection look healthy.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import {
  type Expected,
  type Report,
  expectedFromPayload,
  inspectHome,
} from '../inspect.ts';
import { planApply } from '../plan.ts';
import { materialize, resolveRef, type Payload } from '../source.ts';
import { EXIT_CODES } from '../util.ts';
import {
  cleanup,
  makeHome,
  makeProject,
  makeRemote,
  seedProduced,
  tempDir,
} from './fixture.ts';

type Env = { fx: ReturnType<typeof makeRemote>; home: string; project: string; payload: Payload; expected: Expected; root: string };

function writeInstalled(expected: Expected, payload: Payload): void {
  for (const root of expected.roots) {
    fs.mkdirSync(root.destAbs, { recursive: true });
    for (const file of root.files) {
      const staged = payload.files.find((entry) => entry.sourcePath === file.sourcePath);
      assert.ok(staged !== undefined, `payload has ${file.sourcePath}`);
      fs.mkdirSync(path.dirname(file.destAbs), { recursive: true });
      fs.writeFileSync(file.destAbs, fs.readFileSync(staged.stagingAbs));
      fs.chmodSync(file.destAbs, file.exec ? 0o755 : 0o644);
    }
  }
  for (const file of expected.ownedFiles) {
    const staged = payload.files.find((entry) => entry.sourcePath === file.sourcePath);
    assert.ok(staged !== undefined, `payload has ${file.sourcePath}`);
    fs.mkdirSync(path.dirname(file.destAbs), { recursive: true });
    fs.writeFileSync(file.destAbs, fs.readFileSync(staged.stagingAbs));
    fs.chmodSync(file.destAbs, file.mode);
  }
  for (const seed of expected.seeds) {
    const staged = payload.files.find((entry) => entry.sourcePath === seed.sourcePath);
    assert.ok(staged !== undefined, `payload has ${seed.sourcePath}`);
    fs.mkdirSync(path.dirname(seed.destAbs), { recursive: true });
    fs.writeFileSync(seed.destAbs, fs.readFileSync(staged.stagingAbs));
  }
}

function prepare(root: string): Env {
  const fx = makeRemote(path.join(root, 'src'));
  const home = makeHome(root);
  const project = makeProject(root);
  const scratch = path.join(root, 'scratch');
  fs.mkdirSync(scratch, { recursive: true });
  const payload = materialize(resolveRef(fx.bare, 'main'), path.join(root, 'stage'), { workRoot: scratch });
  const expected = expectedFromPayload(payload, { home, project });
  writeInstalled(expected, payload);
  return { fx, home, project, payload, expected, root };
}

function inspect(env: Env): Report {
  return inspectHome(env.expected);
}

test('inspect: a freshly installed space is all matches', () => {
  const root = tempDir('inspect-clean');
  try {
    const env = prepare(root);
    const report = inspect(env);
    for (const rootCheck of report.roots) {
      assert.equal(rootCheck.status, 'match', `${rootCheck.id} matches: ${JSON.stringify(rootCheck)}`);
      assert.equal(rootCheck.present, true);
    }
    assert.deepEqual(report.ownedFiles.map((file) => file.status), ['match', 'match']);
    assert.deepEqual(report.seeds.map((seed) => seed.present), [true, true]);
    assert.deepEqual(report.duplicates, []);

    const plan = planApply(report);
    assert.equal(plan.kind, 'no-op');
    assert.deepEqual(plan.actions, []);
    assert.equal(plan.exitCode, 0);
  } finally {
    cleanup(root);
  }
});

test('inspect: corrupt and missing files inside an owned root are named, and the plan replaces the root', () => {
  const root = tempDir('inspect-corrupt');
  try {
    const env = prepare(root);
    const roles = env.expected.roots.find((entry) => entry.id === 'roles');
    const skills = env.expected.roots.find((entry) => entry.id === 'skills');
    assert.ok(roles !== undefined && skills !== undefined);
    const orchestrator = roles.files.find((file) => file.rel === 'orchestrator.md');
    const makePlan = skills.files.find((file) => file.rel === 'make-plan/SKILL.md');
    assert.ok(orchestrator !== undefined && makePlan !== undefined);

    fs.writeFileSync(orchestrator.destAbs, '# local edit\n');
    fs.rmSync(makePlan.destAbs);

    const report = inspect(env);
    const rolesCheck = report.roots.find((entry) => entry.id === 'roles');
    const skillsCheck = report.roots.find((entry) => entry.id === 'skills');
    assert.equal(rolesCheck?.status, 'drift');
    assert.deepEqual(rolesCheck?.corrupt, ['orchestrator.md']);
    assert.equal(skillsCheck?.status, 'drift');
    assert.deepEqual(skillsCheck?.missing, ['make-plan/SKILL.md']);

    const plan = planApply(report);
    assert.equal(plan.kind, 'replace');
    const replaceActions = plan.actions.filter((action) => action.kind === 'replace-root');
    assert.deepEqual(replaceActions.map((action) => action.rootId).sort(), ['roles', 'skills']);
  } finally {
    cleanup(root);
  }
});

test('inspect: a file or directory the payload does not explain is foreign and blocks the plan', () => {
  const root = tempDir('inspect-foreign');
  try {
    const env = prepare(root);
    const extensionsDir = path.join(env.home, '.pi/agent/extensions');
    fs.writeFileSync(path.join(extensionsDir, 'not-ours.ts'), 'export {};\n');
    fs.mkdirSync(path.join(extensionsDir, 'stray-dir'), { recursive: true });

    const report = inspect(env);
    const extensionsCheck = report.roots.find((entry) => entry.id === 'extensions');
    assert.deepEqual(extensionsCheck?.foreign, ['not-ours.ts']);
    assert.deepEqual(extensionsCheck?.foreignDirs, ['stray-dir']);
    assert.equal(extensionsCheck?.status, 'drift');

    const plan = planApply(report);
    assert.equal(plan.kind, 'blocked');
    assert.equal(plan.exitCode, EXIT_CODES.foreign);
    const foreign = plan.blocked.find((reason) => reason.kind === 'foreign');
    assert.ok(foreign !== undefined);
    assert.ok(foreign.detail.includes('not-ours.ts'), 'the stop condition names the foreign file');
  } finally {
    cleanup(root);
  }
});

test('inspect: an extension present in both the global and project roots is a duplicate', () => {
  const root = tempDir('inspect-duplicate');
  try {
    const env = prepare(root);
    const projectExtensions = path.join(env.project, '.pi/extensions');
    fs.mkdirSync(path.join(projectExtensions, 'alpha'), { recursive: true });
    fs.writeFileSync(path.join(projectExtensions, 'alpha', 'index.ts'), 'export {};\n');

    const report = inspect(env);
    assert.equal(report.duplicates.length, 1);
    assert.equal(report.duplicates[0].name, 'alpha');
    assert.equal(report.duplicates[0].projectPath, path.join(projectExtensions, 'alpha'));
    assert.equal(report.duplicates[0].globalPath, path.join(env.home, '.pi/agent/extensions/alpha'));

    const plan = planApply(report);
    assert.equal(plan.kind, 'blocked');
    assert.equal(plan.exitCode, EXIT_CODES.duplicate);
    const duplicate = plan.blocked.find((reason) => reason.kind === 'duplicate');
    assert.ok(duplicate !== undefined);
    assert.ok(duplicate.detail.includes('alpha ('));
    assert.ok(duplicate.detail.includes(projectExtensions));
  } finally {
    cleanup(root);
  }
});

test('inspect: the seed is required present but is never compared for content', () => {
  const root = tempDir('inspect-seed');
  try {
    const env = prepare(root);
    const seed = env.expected.seeds[0];
    fs.writeFileSync(seed.destAbs, 'roles:\n  planner: {model: local-edit}\n');

    const edited = inspect(env);
    assert.equal(edited.seeds[0].present, true);
    assert.equal(edited.seeds[0].matchesSource, false);
    const plan = planApply(edited);
    assert.equal(plan.kind, 'no-op', 'a space-edited seed is not drift');

    fs.rmSync(seed.destAbs);
    const deleted = inspect(env);
    assert.equal(deleted.seeds[0].present, false);
    const deletedPlan = planApply(deleted);
    assert.equal(deletedPlan.actions.filter((action) => action.kind === 'write-seed').length, 1);
    const roles = deleted.roots.find((entry) => entry.id === 'roles');
    assert.deepEqual(roles?.missingSeed, ['models.yaml']);
  } finally {
    cleanup(root);
  }
});

test('inspect: produced markdown in the six protected paths is never part of any check', () => {
  const root = tempDir('inspect-protected');
  try {
    const env = prepare(root);
    const produced = seedProduced(path.join(env.home, '.pi/agent/orch/framework'));
    assert.equal(produced.length, 6);
    const before = new Map(produced.map((abs) => [abs, fs.readFileSync(abs, 'utf8')]));

    const report = inspect(env);
    for (const rootCheck of report.roots) {
      for (const rel of [...rootCheck.missing, ...rootCheck.corrupt, ...rootCheck.foreign]) {
        assert.equal(rel.startsWith('..'), false);
      }
    }
    assert.equal(planApply(report).kind, 'no-op', 'protected records are outside the owned tree');
    for (const abs of produced) assert.equal(fs.readFileSync(abs, 'utf8'), before.get(abs));
  } finally {
    cleanup(root);
  }
});

test('inspect: a symlinked destination is reported, never followed', () => {
  const root = tempDir('inspect-symlink');
  try {
    const env = prepare(root);
    const roles = env.expected.roots.find((entry) => entry.id === 'roles');
    assert.ok(roles !== undefined);
    const target = path.join(root, 'elsewhere');
    fs.mkdirSync(target, { recursive: true });
    fs.rmSync(roles.destAbs, { recursive: true, force: true });
    fs.symlinkSync(target, roles.destAbs);

    const report = inspect(env);
    const rolesCheck = report.roots.find((entry) => entry.id === 'roles');
    assert.equal(rolesCheck?.symlink, true);
    assert.equal(rolesCheck?.status, 'symlink');
    const plan = planApply(report);
    assert.equal(plan.kind, 'blocked');
    assert.equal(plan.exitCode, EXIT_CODES.guard);
    assert.ok(
      plan.blocked.some((reason) => reason.kind === 'guard' && reason.detail.includes('is a symlink')),
      'the plan refuses to replace a symlinked root',
    );
  } finally {
    cleanup(root);
  }
});
