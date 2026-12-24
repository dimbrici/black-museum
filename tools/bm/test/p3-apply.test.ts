// P3 tests: the write half. Most cases drive the real CLI, because the acceptance
// rows are stated as `install` runs; the guard and refusal cases call `apply`
// directly with a hand-made plan, which the CLI cannot produce.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { apply } from '../apply.ts';
import type { Plan } from '../plan.ts';
import { materialize, resolveRef } from '../source.ts';
import { BmError, EXIT_CODES } from '../util.ts';
import {
  FIXTURE_TREE,
  PRODUCED_FILES,
  SEED_CONTENT,
  cleanup,
  cliEnv,
  diffHashes,
  hashTree,
  installArgs,
  makeHome,
  makeProject,
  makeRemote,
  runCli,
  seedProduced,
  tempDir,
} from './fixture.ts';

const FRAMEWORK_HOME = '.pi/agent/orch/framework';
const ORCH = path.join(FRAMEWORK_HOME, '.planning/orch');

// The complete content table a full install must produce, as home-relative paths.
const EXPECTED_INSTALL = [
  '.pi/agent/models.json',
  `${ORCH}/install-record.json`,
  `${ORCH}/roles/build_brief.py`,
  `${ORCH}/roles/change_checks.py`,
  `${ORCH}/roles/check_baseline.py`,
  `${ORCH}/roles/check_family.py`,
  `${ORCH}/roles/check_metrics.py`,
  `${ORCH}/roles/check_plan.py`,
  `${ORCH}/roles/check_report.py`,
  `${ORCH}/roles/check_spec_refs.py`,
  `${ORCH}/roles/checks_record.py`,
  `${ORCH}/roles/checks.yaml`,
  `${ORCH}/roles/choose_route.py`,
  `${ORCH}/roles/risk_answers.py`,
  `${ORCH}/roles/executor.md`,
  `${ORCH}/roles/merge_package.py`,
  `${ORCH}/roles/models.yaml`,
  `${ORCH}/roles/open_package.py`,
  `${ORCH}/roles/own_work.py`,
  `${ORCH}/roles/orchestrator.md`,
  `${ORCH}/roles/record_review.py`,
  `${ORCH}/roles/review_cases.py`,
  `${ORCH}/roles/package_file.py`,
  `${ORCH}/roles/prepare_worktree.py`,
  `${ORCH}/roles/resolve_skills.py`,
  `${ORCH}/roles/review_snapshot.py`,
  `${ORCH}/roles/routing_lookup.py`,
  `${ORCH}/roles/start-agent.sh`,
  `${ORCH}/relay-lib.sh`,
  `${ORCH}/relay-template.sh`,
  `${ORCH}/skills/brainstorming/SKILL.md`,
  `${ORCH}/skills/make-plan/SKILL.md`,
  `${ORCH}/skills/make-plan/templates/task.md`,
  '.pi/agent/extensions/alpha/index.ts',
  '.pi/agent/extensions/beta/index.ts',
];

test('install: writes exactly the owned content table, byte for byte, with the exec bit', () => {
  const root = tempDir('apply-table');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);

    const run = runCli([...installArgs(fx, home, project)], env);
    assert.equal(run.code, 0, `install exit ${run.code}: ${run.stdout}${run.stderr}`);
    assert.match(run.stdout, /update: complete sha=[0-9a-f]{12}/);

    const installed = [...hashTree(home).keys()].filter((rel) => !rel.endsWith('/'));
    assert.deepEqual(installed.sort(), [...EXPECTED_INSTALL].sort());

    for (const [source, fixture] of Object.entries(FIXTURE_TREE)) {
      if (source.startsWith('docs/') || source === 'README.md') continue;
      // Match the whole tail below the payload's own base directory, never just the
      // basename: two extensions both end in `index.ts`. The helpers land under a
      // different destination directory per file, so they match on their basename.
      const tail = source.startsWith('framework/helpers/')
        ? path.basename(source)
        : source.replace(/^(framework|pi-extensions)\//, '');
      const rel = installed.find((candidate) => candidate.endsWith(`/${tail}`));
      assert.notEqual(rel, undefined, `${source} is installed`);
      assert.equal(fs.readFileSync(path.join(home, rel as string), 'utf8'), fixture.content, `${source} content`);
    }

    const startAgent = fs.statSync(path.join(home, ORCH, 'roles/start-agent.sh'));
    assert.notEqual(startAgent.mode & 0o111, 0, 'start-agent.sh stays executable');
    for (const rel of installed) {
      if (!rel.endsWith('.sh')) continue;
      assert.notEqual(fs.statSync(path.join(home, rel)).mode & 0o111, 0, `${rel} is executable`);
    }
    // Nothing was written into the consumer project by an install.
    assert.deepEqual(diffHashes(new Map(), hashTree(project)), []);
  } finally {
    cleanup(root);
  }
});

test('install: a second identical run changes no file in the home or the project', () => {
  const root = tempDir('apply-second');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project)];

    const first = runCli(args, env);
    assert.equal(first.code, 0, first.stdout);
    seedProduced(project);
    const homeBefore = hashTree(home);
    const projectBefore = hashTree(project);

    const second = runCli(args, env);
    assert.equal(second.code, 0, second.stdout);
    assert.match(second.stdout, /update: no changes/);
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
    assert.deepEqual(diffHashes(projectBefore, hashTree(project)), []);
  } finally {
    cleanup(root);
  }
});

test('install: a modified destination is replaced inside the owned root and named in the report', () => {
  const root = tempDir('apply-modified');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project)];
    assert.equal(runCli(args, env).code, 0);

    const target = path.join(home, ORCH, 'skills/brainstorming/SKILL.md');
    fs.writeFileSync(target, '# locally edited\n');

    const run = runCli(args, env);
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /skills: replaced /);
    assert.match(run.stdout, /replaced: brainstorming\/SKILL\.md/);
    assert.equal(fs.readFileSync(target, 'utf8'), '# brainstorming\n');
  } finally {
    cleanup(root);
  }
});

test('install: a path the payload does not explain stops the run with exit 5 and is never deleted', () => {
  const root = tempDir('apply-foreign-root');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project)];
    assert.equal(runCli(args, env).code, 0);

    // One stray file and one stray directory, both in framework-owned roots: the
    // extensions root was the only one the first implementation guarded.
    const strayFile = path.join(home, ORCH, 'roles/stray.md');
    const strayDir = path.join(home, ORCH, 'skills/my-skill');
    const strayNested = path.join(strayDir, 'mine.md');
    fs.writeFileSync(strayFile, '# not ours\n');
    fs.mkdirSync(strayDir, { recursive: true });
    fs.writeFileSync(strayNested, '# mine\n');

    const run = runCli(args, env);
    assert.equal(run.code, EXIT_CODES.foreign, run.stdout);
    assert.match(run.stdout, /blocked \(foreign\): foreign path in .*roles: stray\.md/);
    assert.match(run.stdout, /blocked \(foreign\): foreign path in .*skills: my-skill/);
    assert.match(run.stdout, /update: blocked .* exit=5/);

    // Nothing was deleted, and nothing was written into the owned roots either.
    assert.equal(fs.readFileSync(strayFile, 'utf8'), '# not ours\n');
    assert.equal(fs.readFileSync(strayNested, 'utf8'), '# mine\n');
  } finally {
    cleanup(root);
  }
});

test('install: produced markdown in all six protected paths survives in the home and in the project', () => {
  const root = tempDir('apply-protected');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const homeSpace = path.join(home, FRAMEWORK_HOME);
    const ownedFile = path.join(home, ORCH, 'roles/orchestrator.md');
    const installRun = [...installArgs(fx, home, project)];

    // Install first: the owned roots must exist before the records can sit inside
    // them, and the second run is the one that replaces a root around them.
    const first = runCli(installRun, env);
    assert.equal(first.code, 0, first.stdout);

    const seededHome = [...seedProduced(homeSpace), ownedFile];
    const seededProject = seedProduced(project);

    // Make the run write: modify an owned file so a replace happens around the records.
    fs.writeFileSync(ownedFile, '# local edit\n');

    const before = new Map<string, string>();
    for (const abs of [...seededHome, ...seededProject]) {
      if (!fs.existsSync(abs)) continue;
      before.set(abs, fs.readFileSync(abs, 'utf8'));
    }
    assert.equal(before.size, 1 + 6 + 6);

    const run = runCli(installRun, env);
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /replaced: orchestrator\.md/);

    for (const [abs, content] of before) {
      if (abs.endsWith('roles/orchestrator.md')) continue;
      assert.ok(fs.existsSync(abs), `${abs} still exists`);
      assert.equal(fs.readFileSync(abs, 'utf8'), content, `${abs} unchanged`);
    }
  } finally {
    cleanup(root);
  }
});

test('install: the seed is written only when absent, and space-edited content is never replaced', () => {
  const root = tempDir('apply-seed');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project)];
    const seed = path.join(home, ORCH, 'roles/models.yaml');

    const first = runCli(args, env);
    assert.equal(first.code, 0, first.stdout);
    assert.match(first.stdout, new RegExp(`seed routing: written .*models\\.yaml`));
    assert.equal(fs.readFileSync(seed, 'utf8'), SEED_CONTENT);

    // Space edits the seed, and another owned file drifts: the roles root is
    // replaced, the seed keeps the human's content.
    fs.writeFileSync(seed, 'roles:\n  planner: {model: hand-edited}\n');
    fs.writeFileSync(path.join(home, ORCH, 'roles/orchestrator.md'), '# drift\n');
    const second = runCli(args, env);
    assert.equal(second.code, 0, second.stdout);
    assert.match(second.stdout, /roles: replaced /);
    assert.equal(fs.readFileSync(seed, 'utf8'), 'roles:\n  planner: {model: hand-edited}\n');

    // Deleted seed is restored on the next writing run.
    fs.rmSync(seed);
    fs.writeFileSync(path.join(home, ORCH, 'roles/orchestrator.md'), '# drift again\n');
    const third = runCli(args, env);
    assert.equal(third.code, 0, third.stdout);
    assert.match(third.stdout, /seed routing: written /);
    assert.equal(fs.readFileSync(seed, 'utf8'), SEED_CONTENT);

    // A clean run therefore has nothing to do.
    const fourth = runCli(args, env);
    assert.equal(fourth.code, 0, fourth.stdout);
    assert.match(fourth.stdout, /update: no changes/);
  } finally {
    cleanup(root);
  }
});

test('install: an aborted fetch writes nothing and leaves no staging residue', () => {
  const root = tempDir('apply-fault-fetch');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    // A private TMPDIR: staging is created under os.tmpdir(), and the shared one is
    // also used by the other test files that run concurrently, which made the
    // residue comparison see their staging dirs.
    const tmp = path.join(root, 'tmp');
    fs.mkdirSync(tmp, { recursive: true });
    const env = cliEnv(home, { TMPDIR: tmp });
    seedProduced(project);
    const homeBefore = hashTree(home);
    const projectBefore = hashTree(project);

    const run = runCli([...installArgs(fx, home, project), '--fault', 'before-checkout'], env);
    assert.equal(run.code, 2, `expected a fetch exit, got ${run.code}: ${run.stdout}`);
    // The failure line names the class and where it stopped.
    assert.match(run.stdout, /^error \(fetch\): /m);
    assert.match(run.stdout, /fault injection/);

    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
    assert.deepEqual(diffHashes(projectBefore, hashTree(project)), []);
    const stagingAfter = fs.readdirSync(tmp).filter((name) => name.startsWith('bm-stage-'));
    assert.deepEqual(stagingAfter, [], 'no staging directory is left behind');
    assert.deepEqual(
      [...hashTree(home).keys()].filter((rel) => rel.includes('.bm-stage-')),
      [],
      'no staging directory inside the home',
    );
  } finally {
    cleanup(root);
  }
});

test('install: an aborted swap restores every swapped root and keeps the .old copies', () => {
  const root = tempDir('apply-fault-swap');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    assert.equal(runCli([...installArgs(fx, home, project)], env).code, 0);

    const rolesDir = path.join(home, ORCH, 'roles');
    const skillsDir = path.join(home, ORCH, 'skills');
    fs.writeFileSync(path.join(rolesDir, 'orchestrator.md'), '# edited roles\n');
    fs.writeFileSync(path.join(skillsDir, 'make-plan/SKILL.md'), '# edited skills\n');
    const rolesBefore = hashTree(rolesDir);
    const skillsBefore = hashTree(skillsDir);
    const homeBefore = hashTree(home);

    // Order in the table puts roles before skills: swap roles, then abort.
    const run = runCli([...installArgs(fx, home, project), '--fault', 'after-root:roles'], env);
    assert.equal(run.code, 7, `expected an apply exit, got ${run.code}: ${run.stdout}`);
    assert.match(run.stdout, /error \(apply\)/);
    assert.match(run.stdout, /\.old copies are kept/);

    assert.deepEqual(diffHashes(rolesBefore, hashTree(rolesDir)), [], 'the swapped root is back to its pre-run state');
    assert.deepEqual(diffHashes(skillsBefore, hashTree(skillsDir)), []);
    assert.equal(fs.readFileSync(path.join(rolesDir, 'orchestrator.md'), 'utf8'), '# edited roles\n');
    assert.equal(fs.readFileSync(path.join(skillsDir, 'make-plan/SKILL.md'), 'utf8'), '# edited skills\n');

    const oldRoles = path.join(home, ORCH, 'roles.old');
    assert.ok(fs.existsSync(oldRoles), `${oldRoles} holds the pre-run state`);
    assert.deepEqual(diffHashes(rolesBefore, hashTree(oldRoles)), []);
    assert.deepEqual([...homeBefore.keys()].filter((rel) => rel.includes('.bm-stage-')), []);
  } finally {
    cleanup(root);
  }
});



test('install: a lost exec bit on an owned file is repaired, not reported as no change', () => {
  const root = tempDir('apply-mode');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project)];
    assert.equal(runCli(args, env).code, 0);

    const relay = path.join(home, ORCH, 'relay-lib.sh');
    assert.notEqual(fs.statSync(relay).mode & 0o111, 0, 'start state is executable');
    fs.chmodSync(relay, 0o644);

    const run = runCli(args, env);
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /file relay-lib: written /);
    assert.notEqual(fs.statSync(relay).mode & 0o111, 0, 'the exec bit is back');
  } finally {
    cleanup(root);
  }
});

test('apply: the protected-path guard refuses a hand-made plan before any write', () => {
  const root = tempDir('apply-guard');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const scratch = path.join(root, 'scratch');
    fs.mkdirSync(scratch, { recursive: true });
    const payload = materialize(resolveRef(fx.bare, 'main'), path.join(root, 'stage'), { workRoot: scratch });

    const protectedDest = path.join(home, FRAMEWORK_HOME, '.planning/ledger');
    const plan: Plan = {
      kind: 'replace',
      actions: [
        {
          kind: 'replace-root',
          rootId: 'roles',
          destAbs: protectedDest,
          added: [],
          changed: [],
          modeChanged: [],
          removed: [],
        },
      ],
      blocked: [],
      notes: [],
      exitCode: 0,
    };
    const homeBefore = hashTree(home);
    assert.throws(
      () => apply(plan, payload, { home, project, identity: 'current-ref' }),
      (error: unknown) => error instanceof BmError && error.kind === 'guard',
    );
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), [], 'the guard fires before the first write');
  } finally {
    cleanup(root);
  }
});

test('apply: a blocked plan is refused rather than partially executed', () => {
  const root = tempDir('apply-blocked');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const scratch = path.join(root, 'scratch');
    fs.mkdirSync(scratch, { recursive: true });
    const payload = materialize(resolveRef(fx.bare, 'main'), path.join(root, 'stage'), { workRoot: scratch });
    const plan: Plan = {
      kind: 'blocked',
      actions: [],
      blocked: [{ kind: 'foreign', detail: 'foreign file', exitCode: 5 }],
      notes: [],
      exitCode: 5,
    };
    assert.throws(
      () => apply(plan, payload, { home, project, identity: 'current-ref' }),
      (error: unknown) => error instanceof BmError && error.kind === 'apply',
    );
    assert.equal(fs.existsSync(path.join(home, FRAMEWORK_HOME)), false);
  } finally {
    cleanup(root);
  }
});

void PRODUCED_FILES;

// The record is the only thing `check --identity recorded` can compare against, so
// an install that leaves the tree healthy must leave a usable record behind, even
// when it wrote no file: otherwise its own check fails on the home it just blessed.


test('install: a foreign path in any owned root blocks the run and deletes nothing', () => {
  const root = tempDir('apply-foreign-any-root');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project)];
    assert.equal(runCli(args, env).code, 0);

    const strayTop = path.join(home, ORCH, 'skills/scratch.md');
    const strayNested = path.join(home, ORCH, 'roles/mine/notes.md');
    fs.writeFileSync(strayTop, '# mine\n');
    fs.mkdirSync(path.dirname(strayNested), { recursive: true });
    fs.writeFileSync(strayNested, '# mine\n');
    const homeBefore = hashTree(home);

    const run = runCli(args, env);
    assert.equal(run.code, EXIT_CODES.foreign, run.stdout);
    assert.match(run.stdout, /blocked \(foreign\): /);
    assert.match(run.stdout, /scratch\.md/);
    assert.match(run.stdout, /notes\.md/);
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), [], 'a blocked run writes and deletes nothing');
    assert.equal(fs.readFileSync(strayTop, 'utf8'), '# mine\n');
    assert.equal(fs.readFileSync(strayNested, 'utf8'), '# mine\n');
  } finally {
    cleanup(root);
  }
});

// D3 regression: the stale line must not print the same sha on both sides.
