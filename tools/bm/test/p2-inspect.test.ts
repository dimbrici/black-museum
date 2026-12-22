// P2 tests: one inspection, then one plan built from it. The "installed" state is
// written directly from the payload with this file's own copy loop, so a bug in
// apply cannot make a broken inspection look healthy.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import {
  type CheckIdentity,
  type Expected,
  type Report,
  expectedFromPayload,
  inspectHome,
} from '../inspect.ts';
import { formatCheck, planApply } from '../plan.ts';
import { materialize, resolveRef, type Payload } from '../source.ts';
import { EXIT_CODES } from '../util.ts';
import {
  cleanup,
  fullPath,
  makeHome,
  makeProject,
  makeRemote,
  seedProduced,
  tempDir,
} from './fixture.ts';

type Env = { fx: ReturnType<typeof makeRemote>; home: string; project: string; payload: Payload; expected: Expected; root: string };

function writeInstalled(expected: Expected, payload: Payload, options: { includeGated?: boolean } = {}): void {
  const includeGated = options.includeGated ?? true;
  for (const root of expected.roots) {
    if (root.gate !== null && !includeGated) continue;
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

function prepare(root: string, identity: CheckIdentity = 'current-ref'): Env {
  const fx = makeRemote(path.join(root, 'src'));
  const home = makeHome(root);
  const project = makeProject(root);
  const scratch = path.join(root, 'scratch');
  fs.mkdirSync(scratch, { recursive: true });
  const payload = materialize(resolveRef(fx.bare, 'main'), path.join(root, 'stage'), { workRoot: scratch });
  const expected = expectedFromPayload(payload, { home, project, identity });
  writeInstalled(expected, payload);
  return { fx, home, project, payload, expected, root };
}

function inspect(env: Env, stale: { recordedSha: string; currentSha: string } | null = null): Report {
  return inspectHome(env.expected, { env: { PATH: fullPath(env.home) }, stale });
}

test('inspect: a freshly installed space is all matches, with prerequisites present', () => {
  const root = tempDir('inspect-clean');
  try {
    const env = prepare(root);
    const report = inspect(env);
    assert.deepEqual(report.prerequisites.missing, []);
    for (const name of ['git', 'node', path.join(env.home, '.local', 'bin')]) {
      assert.ok(report.prerequisites.present.includes(name), `${name} is present`);
    }
    for (const rootCheck of report.roots) {
      assert.equal(rootCheck.status, 'match', `${rootCheck.id} matches: ${JSON.stringify(rootCheck)}`);
      assert.equal(rootCheck.present, true);
    }
    assert.deepEqual(report.ownedFiles.map((file) => file.status), ['match', 'match']);
    assert.deepEqual(report.seeds.map((seed) => seed.present), [true, true]);
    assert.deepEqual(report.extensions.foreign, []);
    assert.deepEqual(report.duplicates, []);
    assert.equal(report.extensions.present, true);
    assert.equal(report.record.exists, false);
    assert.equal(report.record.sha, null);
    assert.equal(report.record.path, path.join(env.home, '.pi/agent/orch/framework/.planning/orch/install-record.json'));

    const plan = planApply(report);
    assert.equal(plan.kind, 'no-op');
    assert.deepEqual(plan.actions, []);
    assert.equal(plan.exitCode, 0);

    const check = formatCheck(report);
    assert.equal(check.exitCode, 0);
    assert.ok(check.lines.some((line) => line.includes(`sha=${report.resolved.shortSha}`)), 'check names the sha');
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

    const check = formatCheck(report);
    assert.equal(check.exitCode, EXIT_CODES.drift);
    assert.ok(check.lines.some((line) => line.includes('orchestrator.md')), 'check names the corrupt file');
    assert.ok(check.lines.some((line) => line.includes('make-plan/SKILL.md')), 'check names the missing file');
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
    assert.deepEqual(report.extensions.foreign, ['not-ours.ts', 'stray-dir']);
    const extensionsCheck = report.roots.find((entry) => entry.id === 'extensions');
    assert.equal(extensionsCheck?.status, 'drift');

    const plan = planApply(report, { allowGatedExtensions: true });
    assert.equal(plan.kind, 'blocked');
    assert.equal(plan.exitCode, EXIT_CODES.foreign);
    const foreign = plan.blocked.find((reason) => reason.kind === 'foreign');
    assert.ok(foreign !== undefined);
    assert.ok(foreign.detail.includes('not-ours.ts'), 'the stop condition names the foreign file');

    const check = formatCheck(report);
    assert.equal(check.exitCode, EXIT_CODES.foreign);
    assert.ok(check.lines.some((line) => line.includes('not-ours.ts')));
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

    const plan = planApply(report, { allowGatedExtensions: true });
    assert.equal(plan.kind, 'blocked');
    assert.equal(plan.exitCode, EXIT_CODES.duplicate);
    const duplicate = plan.blocked.find((reason) => reason.kind === 'duplicate');
    assert.ok(duplicate !== undefined);
    assert.ok(duplicate.detail.includes('alpha ('));
    assert.ok(duplicate.detail.includes(projectExtensions));

    const check = formatCheck(report);
    assert.equal(check.exitCode, EXIT_CODES.duplicate);
  } finally {
    cleanup(root);
  }
});

test('inspect: missing prerequisites are named, including the launcher directory on PATH', () => {
  const root = tempDir('inspect-prereq');
  try {
    const env = prepare(root);

    const emptyPath = inspectHome(env.expected, { env: { PATH: '/nonexistent' }, stale: null });
    assert.deepEqual(emptyPath.prerequisites.missing.sort(), [
      'git',
      'node',
      `${path.join(env.home, '.local', 'bin')} (not on PATH)`,
    ].sort());

    // git and node reachable, launcher directory not: exactly one prerequisite missing.
    const nodeDir = path.dirname(process.execPath);
    const withoutLauncher = inspectHome(env.expected, {
      env: { PATH: [nodeDir, '/usr/bin', '/bin'].join(path.delimiter) },
      stale: null,
    });
    assert.deepEqual(withoutLauncher.prerequisites.missing, [`${path.join(env.home, '.local', 'bin')} (not on PATH)`]);
    assert.equal(withoutLauncher.roots.every((entry) => entry.status === 'match'), true, 'drift is independent of prerequisites');

    const plan = planApply(emptyPath);
    assert.equal(plan.kind, 'blocked');
    assert.equal(plan.exitCode, EXIT_CODES.prerequisite);
    const check = formatCheck(emptyPath);
    assert.equal(check.exitCode, EXIT_CODES.prerequisite);
    assert.ok(check.lines.some((line) => line.startsWith('prerequisite missing: git')));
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
    assert.equal(formatCheck(edited).exitCode, 0, 'a space-edited seed is not drift');
    const plan = planApply(edited);
    assert.deepEqual(plan.actions.filter((action) => action.kind === 'write-seed'), []);

    fs.rmSync(seed.destAbs);
    const deleted = inspect(env);
    assert.equal(deleted.seeds[0].present, false);
    const deletedPlan = planApply(deleted);
    assert.equal(deletedPlan.actions.filter((action) => action.kind === 'write-seed').length, 1);
    assert.notEqual(formatCheck(deleted).exitCode, 0, 'a missing seed is drift');
    const roles = deleted.roots.find((entry) => entry.id === 'roles');
    assert.deepEqual(roles?.missingSeed, ['models.yaml']);
  } finally {
    cleanup(root);
  }
});

test('plan: a gated root that is absent is deferred, never written without authority', () => {
  const root = tempDir('plan-gated');
  try {
    const env = prepare(root);
    fs.rmSync(path.join(env.home, '.pi/agent/extensions'), { recursive: true, force: true });

    const report = inspect(env);
    const withoutAuthority = planApply(report);
    const deferred = withoutAuthority.actions.filter((action) => action.kind === 'defer-gated');
    assert.equal(deferred.length, 1);
    assert.equal(deferred[0].kind === 'defer-gated' ? deferred[0].rootId : '', 'extensions');
    assert.equal(
      withoutAuthority.actions.some((action) => action.kind === 'replace-root' && action.rootId === 'extensions'),
      false,
    );

    const withAuthority = planApply(report, { allowGatedExtensions: true });
    assert.equal(
      withAuthority.actions.some((action) => action.kind === 'replace-root' && action.rootId === 'extensions'),
      true,
    );
  } finally {
    cleanup(root);
  }
});

test('check: the comparison identity is a parameter, not a default', () => {
  const root = tempDir('inspect-identity');
  try {
    const env = prepare(root, 'current-ref');
    const current = formatCheck(inspect(env));
    assert.ok(current.lines.some((line) => line.includes('identity=current-ref')));
    assert.equal(current.lines.some((line) => line.includes('install record')), false, 'current-ref never consults the record');

    const recordedExpected = expectedFromPayload(env.payload, {
      home: env.home,
      project: env.project,
      identity: 'recorded',
    });
    const noRecord = formatCheck(inspectHome(recordedExpected, { env: { PATH: fullPath(env.home) }, stale: null }));
    assert.notEqual(noRecord.exitCode, 0);
    assert.ok(noRecord.lines.some((line) => line.includes('identity=recorded')));
    assert.ok(noRecord.lines.some((line) => line.includes('install record')), 'the missing record is reported');

    // A stale record is reported as a note; a matching tree still passes.
    const later = 'b'.repeat(40);
    const staleReport = inspectHome(recordedExpected, {
      env: { PATH: fullPath(env.home) },
      stale: { recordedSha: env.payload.resolved.sha, currentSha: later },
    });
    assert.equal(staleReport.stale?.isStale, true);
    const staleCheck = formatCheck(staleReport);
    assert.ok(staleCheck.lines.some((line) => line.includes('is behind current ref')));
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
    assert.equal(formatCheck(report).exitCode, 0, 'protected records are outside the owned tree');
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
    assert.notEqual(formatCheck(report).exitCode, 0, 'a symlinked root is not a match');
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
