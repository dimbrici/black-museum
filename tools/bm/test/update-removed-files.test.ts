// A newer version may no longer ship a file. `bm update` removes that file when it
// installed it itself and nobody edited it since. Everything else in an owned folder
// still stops the run, because a folder is replaced as a whole.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { EXIT_CODES } from '../util.ts';
import {
  cleanup,
  cliEnv,
  diffHashes,
  hashTree,
  makeFrameworkRepo,
  makeHome,
  removeFrameworkFile,
  runCli,
  tempDir,
} from './fixture.ts';

const ORCH = '.pi/agent/orch/framework/.planning/orch';
const TEMPLATES = `${ORCH}/skills/make-plan/templates`;
const TASK = `${TEMPLATES}/task.md`;
const BETA = '.pi/agent/extensions/beta';
const RECORD = `${ORCH}/install-record.json`;

type Machine = {
  at: (rel: string) => string;
  update: () => { code: number; stdout: string };
  drop: () => void;
};

// A machine with the first version installed. `drop` commits a version without two of its files.
function onMachine(name: string, body: (machine: Machine) => void): void {
  const root = tempDir('update-removed');
  try {
    const home = makeHome(root);
    const framework = makeFrameworkRepo(path.join(root, 'fw'));
    const update = () => runCli(['update', '--framework', framework.repo, '--home', home], cliEnv(home));
    const first = update();
    assert.equal(first.code, 0, `${name}: ${first.stdout}`);
    body({
      at: (rel) => path.join(home, rel),
      update,
      drop: () => {
        removeFrameworkFile(framework.repo, 'framework/skills/make-plan/templates/task.md');
        removeFrameworkFile(framework.repo, 'pi-extensions/beta/index.ts');
        framework.commit('ship two files less');
      },
    });
  } finally {
    cleanup(root);
  }
}

// The upgrade must stop, name the path, and leave the home as it was.
function assertBlocked({ at, update }: Machine, named: RegExp): string {
  const before = hashTree(at('.pi'));
  const run = update();
  assert.equal(run.code, EXIT_CODES.foreign, run.stdout);
  assert.match(run.stdout, named);
  assert.deepEqual(diffHashes(before, hashTree(at('.pi'))), []);
  return run.stdout;
}

test('update: removes the files it installed that the new version no longer ships', () => {
  onMachine('removed', ({ at, update, drop }) => {
    drop();
    const run = update();
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /removed: .*templates\/task\.md/);
    assert.match(run.stdout, /removed: .*beta\/index\.ts/);
    assert.ok(!fs.existsSync(at(TEMPLATES)));
    assert.ok(!fs.existsSync(at(BETA)));
    assert.match(update().stdout, /^update: no changes/m);
  });
});

test('update: a removed file that was edited blocks the run', () => {
  onMachine('edited', (machine) => {
    machine.drop();
    fs.appendFileSync(machine.at(TASK), 'my own note\n');
    assertBlocked(machine, /blocked \(foreign\): .*templates\/task\.md/);
  });
});

test('update: a file of the user beside a removed one blocks the run', () => {
  onMachine('beside', (machine) => {
    machine.drop();
    fs.writeFileSync(machine.at(`${BETA}/mine.ts`), 'export {};\n');
    const said = assertBlocked(machine, /blocked \(foreign\): .*beta\/mine\.ts/);
    assert.doesNotMatch(said, /beta\/index\.ts/);
  });
});

test('update: a symlink in place of a removed file blocks the run', () => {
  onMachine('symlink', (machine) => {
    machine.drop();
    const copy = machine.at('copy.md');
    fs.copyFileSync(machine.at(TASK), copy);
    fs.rmSync(machine.at(TASK));
    fs.symlinkSync(copy, machine.at(TASK));
    assertBlocked(machine, /blocked \(foreign\): .*templates\/task\.md/);
  });
});

test('update: without a list of installed files it blocks and says what to do', () => {
  for (const record of [null, 'not json', '{"sha":"abc"}', '{"files":{"skills":["make-plan/templates/task.md"]}}']) {
    onMachine(`record ${record}`, (machine) => {
      machine.drop();
      if (record === null) fs.rmSync(machine.at(RECORD));
      else fs.writeFileSync(machine.at(RECORD), record);
      assertBlocked(machine, /earlier bm version.*delete it.*bm update/);
    });
  }
});

test('update: a machine that already matches gets the missing list, so its next update works', () => {
  onMachine('backfill', ({ at, update, drop }) => {
    fs.rmSync(at(RECORD));
    assert.match(update().stdout, /^update: no changes/m);
    drop();
    const run = update();
    assert.equal(run.code, 0, run.stdout);
    assert.ok(!fs.existsSync(at(TASK)));
  });
});
