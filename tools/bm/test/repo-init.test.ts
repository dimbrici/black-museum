// `bm init` sets up one repository and points it at what the CLI install put in the
// home: links, not copies.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import {
  PRODUCED_FILES,
  cleanup,
  cliEnv,
  diffHashes,
  hashTree,
  makeFrameworkRepo,
  makeHome,
  makeRepoProject,
  runCli,
  tempDir,
} from './fixture.ts';

const HOME_ORCH = '.pi/agent/orch/framework/.planning/orch';

function world() {
  const root = tempDir('repo-init');
  const home = makeHome(root);
  const framework = makeFrameworkRepo(path.join(root, 'fw')).repo;
  const project = makeRepoProject(path.join(root, 'p'));
  const env = cliEnv(home);
  const args = (verb: string, extra: string[] = []) => [verb, '--project', project, '--framework', framework, '--home', home, ...extra];
  const update = () => runCli(['update', '--framework', framework, '--home', home], env);
  return { root, home, framework, project, env, args, update };
}

const orch = (project: string, rel: string) => path.join(project, '.planning/orch', rel);

test('init: points the repo at the home with links and seeds models.yaml and checks.yaml once', () => {
  const w = world();
  try {
    assert.equal(w.update().code, 0);
    const run = runCli(w.args('init'), w.env);
    assert.equal(run.code, 0, run.stdout + run.stderr);
    const link = orch(w.project, 'roles/orchestrator.md');
    assert.ok(fs.lstatSync(link).isSymbolicLink());
    assert.equal(fs.readlinkSync(link), path.join(w.home, HOME_ORCH, 'roles/orchestrator.md'));
    assert.ok(fs.lstatSync(orch(w.project, 'skills')).isSymbolicLink());
    assert.ok(fs.lstatSync(orch(w.project, 'relay-lib.sh')).isSymbolicLink());
    for (const seed of ['models.yaml', 'checks.yaml']) {
      assert.ok(fs.lstatSync(orch(w.project, `roles/${seed}`)).isFile(), `${seed} is a real file`);
    }
    assert.ok(!fs.existsSync(orch(w.project, 'init-record.json')));
  } finally {
    cleanup(w.root);
  }
});

test('init: ignores what is machine-local and keeps the repo own .gitignore lines', () => {
  const w = world();
  try {
    fs.writeFileSync(path.join(w.project, '.gitignore'), 'dist/\n');
    assert.equal(w.update().code, 0);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    const text = fs.readFileSync(path.join(w.project, '.gitignore'), 'utf8');
    assert.ok(text.startsWith('dist/\n'));
    assert.equal(text.split('.planning/ledger/').length, 2, 'the block is written once');
    assert.match(text, /^\.planning\/orch\/skills$/m);
    assert.match(text, /^!\.planning\/orch\/roles\/models\.yaml$/m);
    assert.match(text, /^!\.planning\/orch\/roles\/checks\.yaml$/m);
    assert.doesNotMatch(text, /^\.planning\/?$/m, 'specs and decisions stay committable');
  } finally {
    cleanup(w.root);
  }
});

test('init: a repeat run changes nothing, and never touches an edited seed', () => {
  const w = world();
  try {
    assert.equal(w.update().code, 0);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    fs.appendFileSync(orch(w.project, 'roles/models.yaml'), '# mine\n');
    fs.writeFileSync(orch(w.project, 'roles/checks.yaml'), 'checks: []\n');
    const before = hashTree(w.project);
    const again = runCli(w.args('init'), w.env);
    assert.equal(again.code, 0, again.stdout);
    assert.deepEqual(diffHashes(before, hashTree(w.project)), []);
    assert.match(fs.readFileSync(orch(w.project, 'roles/models.yaml'), 'utf8'), /# mine/);
  } finally {
    cleanup(w.root);
  }
});

test('check: a repo set up before checks.yaml existed is told, and init adds the file', () => {
  const w = world();
  try {
    assert.equal(w.update().code, 0);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    fs.appendFileSync(orch(w.project, 'roles/models.yaml'), '# mine\n');
    fs.rmSync(orch(w.project, 'roles/checks.yaml'));
    const missing = runCli(w.args('check'), w.env);
    assert.equal(missing.code, 4);
    assert.match(missing.stdout, /^missing: \.planning\/orch\/roles\/checks\.yaml$/m);
    const run = runCli(w.args('init'), w.env);
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /seed checks: create \(seed-only\)/);
    assert.match(run.stdout, /seed routing: kept, never overwritten/);
    assert.equal(runCli(w.args('check'), w.env).code, 0);
    assert.match(fs.readFileSync(orch(w.project, 'roles/models.yaml'), 'utf8'), /# mine/);
  } finally {
    cleanup(w.root);
  }
});

test('init: repairs a machine the install left unset (postinstall was skipped)', () => {
  const w = world();
  try {
    const run = runCli(w.args('init'), w.env);
    assert.equal(run.code, 0, run.stdout + run.stderr);
    assert.match(run.stdout, /machine setup missing or stale; running update/);
    assert.ok(fs.existsSync(path.join(w.home, HOME_ORCH, 'roles/orchestrator.md')));
    assert.ok(fs.lstatSync(orch(w.project, 'skills')).isSymbolicLink());
  } finally {
    cleanup(w.root);
  }
});

test('init --dry-run: prints the plan and writes nothing, not even the machine', () => {
  const w = world();
  try {
    const before = hashTree(w.root);
    const run = runCli(w.args('init', ['--dry-run']), w.env);
    assert.equal(run.code, 0, run.stdout + run.stderr);
    assert.match(run.stdout, /dry-run: wrote nothing/);
    assert.deepEqual(diffHashes(before, hashTree(w.root)), []);
  } finally {
    cleanup(w.root);
  }
});

test('init: replaces the copies an older init made, and the deed that listed them', () => {
  const w = world();
  try {
    fs.mkdirSync(orch(w.project, 'roles'), { recursive: true });
    fs.writeFileSync(orch(w.project, 'roles/orchestrator.md'), '# old copy\n');
    fs.writeFileSync(
      orch(w.project, 'init-record.json'),
      JSON.stringify({ schemaVersion: 1, tableVersion: 'bm-owned-table/v1', sha: 'a'.repeat(40), shortSha: 'a'.repeat(12), initiatedAt: '2026-01-01T00:00:00Z', installedPaths: ['.planning/orch/roles/orchestrator.md'] }),
    );
    assert.equal(w.update().code, 0);
    const run = runCli(w.args('init'), w.env);
    assert.equal(run.code, 0, run.stdout + run.stderr);
    assert.ok(fs.lstatSync(orch(w.project, 'roles/orchestrator.md')).isSymbolicLink());
    assert.ok(!fs.existsSync(orch(w.project, 'init-record.json')));
  } finally {
    cleanup(w.root);
  }
});

test('init: a file that is not an older copy stops the run (exit 5) until --overwrite', () => {
  const w = world();
  try {
    fs.mkdirSync(orch(w.project, 'roles'), { recursive: true });
    fs.writeFileSync(orch(w.project, 'roles/orchestrator.md'), '# mine\n');
    assert.equal(w.update().code, 0);
    const stop = runCli(w.args('init'), w.env);
    assert.equal(stop.code, 5, stop.stdout);
    assert.equal(fs.readFileSync(orch(w.project, 'roles/orchestrator.md'), 'utf8'), '# mine\n');
    assert.equal(runCli(w.args('init', ['--overwrite']), w.env).code, 0);
  } finally {
    cleanup(w.root);
  }
});

test('init: leaves the produced records alone', () => {
  const w = world();
  try {
    for (const [rel, content] of Object.entries(PRODUCED_FILES)) {
      fs.mkdirSync(path.dirname(path.join(w.project, rel)), { recursive: true });
      fs.writeFileSync(path.join(w.project, rel), content);
    }
    assert.equal(w.update().code, 0);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    for (const [rel, content] of Object.entries(PRODUCED_FILES)) {
      assert.equal(fs.readFileSync(path.join(w.project, rel), 'utf8'), content);
    }
  } finally {
    cleanup(w.root);
  }
});

test('check: passes after init, names a missing link, and init repairs it', () => {
  const w = world();
  try {
    assert.equal(w.update().code, 0);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    const ok = runCli(w.args('check'), w.env);
    assert.equal(ok.code, 0, ok.stdout);
    fs.rmSync(orch(w.project, 'skills'));
    const bad = runCli(w.args('check'), w.env);
    assert.equal(bad.code, 4, bad.stdout);
    assert.match(bad.stdout, /missing link: \.planning\/orch\/skills/);
    assert.equal(runCli(w.args('init'), w.env).code, 0);
    assert.equal(runCli(w.args('check'), w.env).code, 0);
  } finally {
    cleanup(w.root);
  }
});

test('check: fails when the machine setup is absent', () => {
  const w = world();
  try {
    const bad = runCli(w.args('check'), w.env);
    assert.equal(bad.code, 4, bad.stdout);
    assert.match(bad.stdout, /machine setup missing or stale/);
  } finally {
    cleanup(w.root);
  }
});
