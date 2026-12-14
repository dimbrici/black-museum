// A1: a fresh init on an empty consumer repository writes exactly the owned set,
// the routing seed, and the deed — and nothing else (R1, R4, R7, R10).

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import test from 'node:test';
import {
  EXECUTABLE_INSTALLED,
  EXPECTED_INSTALLED,
  INIT_RECORD,
  ROUTING_FILE,
  cleanup,
  cliEnv,
  isExecutableFile,
  makeFrameworkRepo,
  makeRepoProject,
  readInitRecordFile,
  repoArgs,
  runCli,
  tempDir,
} from './fixture.ts';

const RECORD_FIELDS = [
  'schemaVersion',
  'tableVersion',
  'sha',
  'shortSha',
  'initiatedAt',
  'installedPaths',
];

function installedFiles(project: string): string[] {
  const found: string[] = [];
  const visit = (dir: string): void => {
    for (const name of fs.readdirSync(dir).sort()) {
      const abs = path.join(dir, name);
      if (fs.lstatSync(abs).isDirectory()) {
        visit(abs);
        continue;
      }
      found.push(path.relative(project, abs).split(path.sep).join('/'));
    }
  };
  visit(project);
  return found;
}

test('init: a fresh consumer repo gets exactly the owned set, the seed, and the record', () => {
  const root = tempDir('init-fresh');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));

    const run = runCli(repoArgs('init', project, framework.repo), cliEnv(os.tmpdir()));
    assert.equal(run.code, 0, run.stdout + run.stderr);

    const installed = installedFiles(project).filter((rel) => rel !== INIT_RECORD && rel !== ROUTING_FILE);
    assert.deepEqual(installed, [...EXPECTED_INSTALLED].sort());

    // R10: the two owned helper files are executable at their declared mode.
    for (const rel of EXECUTABLE_INSTALLED) {
      assert.ok(isExecutableFile(path.join(project, rel)), `${rel} is 0755`);
    }

    // R1: the record holds exactly the stated fields and nothing else.
    const record = readInitRecordFile(project);
    assert.deepEqual(Object.keys(record).sort(), [...RECORD_FIELDS].sort());
    assert.equal(record.schemaVersion, 1);
    assert.equal(record.tableVersion, 'bm-owned-table/v1');
    assert.equal(record.sha, framework.sha());
    assert.equal(record.shortSha, framework.sha().slice(0, 12));
    assert.match(String(record.initiatedAt), /^\d{4}-\d{2}-\d{2}T/);
    assert.deepEqual(record.installedPaths, [...EXPECTED_INSTALLED].sort());

    // R7: the routing seed is created once and is not part of the claimed set.
    assert.ok(fs.existsSync(path.join(project, ROUTING_FILE)), 'the seed exists');
    assert.ok(
      !(record.installedPaths as string[]).includes(ROUTING_FILE),
      'the space-owned seed is never claimed as framework-owned',
    );

    // R8: init writes nothing into either extensions root.
    assert.ok(!fs.existsSync(path.join(project, '.pi')), 'no project extensions root');
  } finally {
    cleanup(root);
  }
});

test('init: the run explains itself before writing, and a repeat run changes nothing', () => {
  const root = tempDir('init-repeat');
  try {
    const framework = makeFrameworkRepo(path.join(root, 'framework'));
    const project = makeRepoProject(path.join(root, 'project'));

    const first = runCli(repoArgs('init', project, framework.repo), cliEnv(os.tmpdir()));
    assert.equal(first.code, 0, first.stdout);
    // No unprinted fallback: every framework path is printed as it is written.
    for (const rel of EXPECTED_INSTALLED) {
      const suffix = EXECUTABLE_INSTALLED.includes(rel) ? ' \\(0755\\)' : '';
      assert.match(first.stdout, new RegExp(`^write: ${rel.replace(/[.]/g, '\\.')}${suffix}$`, 'm'));
    }
    const recordBytes = fs.readFileSync(path.join(project, INIT_RECORD), 'utf8');

    const second = runCli(repoArgs('init', project, framework.repo), cliEnv(os.tmpdir()));
    assert.equal(second.code, 0, second.stdout);
    assert.match(second.stdout, /^init: 0 written, 19 unchanged, 0 retired /m);
    assert.equal(fs.readFileSync(path.join(project, INIT_RECORD), 'utf8'), recordBytes);
  } finally {
    cleanup(root);
  }
});
