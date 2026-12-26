// The optional pi packages `bm install` adds: the table in package.json, which
// entries a run selects, and the real CLI driving a stand-in `pi`.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { planPackages, readPiPackages, type PiPackage } from '../packages.ts';
import { EXIT_CODES } from '../util.ts';
import {
  cleanup,
  cliEnv,
  findOnPath,
  installArgs,
  makeHome,
  makeProject,
  makeRemote,
  piCalls,
  runCli,
  stubBin,
  tempDir,
} from './fixture.ts';

const METER_SOURCE = 'git:github.com/dimbrici/pi-meter@v0.5.1';
const CHOICES = '.pi/agent/orch/framework/package-choices.json';

const ON: PiPackage = { name: 'on', source: 'git:example.com/o/on@v1.0.0', default: true };
const OFF: PiPackage = { name: 'off', source: 'git:example.com/o/off@v1.0.0', default: false };

const actions = (plan: ReturnType<typeof planPackages>): string[] =>
  plan.steps.map((step) => `${step.name}:${step.action}`);

test('packages: with no flags and no saved choice the defaults decide', () => {
  const plan = planPackages([ON, OFF], {}, { with: [], without: [] });
  assert.deepEqual(actions(plan), ['on:install', 'off:skip']);
  assert.deepEqual(plan.choices, {}, 'a default is not a choice');
});

test('packages: a flag beats the default and is remembered', () => {
  const plan = planPackages([ON, OFF], {}, { with: ['off'], without: ['on'] });
  assert.deepEqual(actions(plan), ['on:remove', 'off:install']);
  assert.deepEqual(plan.choices, { on: false, off: true });
});

test('packages: a saved choice beats the default, and only --without removes', () => {
  const plan = planPackages([ON, OFF], { on: false, off: true }, { with: [], without: [] });
  assert.deepEqual(actions(plan), ['on:skip', 'off:install']);
});

test('packages: the table is read from the manifest, and a malformed entry is refused', () => {
  assert.deepEqual(readPiPackages({}), []);
  assert.deepEqual(
    readPiPackages({ bm: { piPackages: { on: { source: ON.source, default: true } } } }),
    [ON],
  );
  for (const bad of [{ default: true }, { source: '', default: true }, { source: 'x' }, null]) {
    assert.throws(() => readPiPackages({ bm: { piPackages: { on: bad } } }), /bm\.piPackages\.on/);
  }
});

test('packages: this package declares pi-meter, on by default and pinned to a tag', () => {
  const manifest = JSON.parse(
    fs.readFileSync(path.join(import.meta.dirname, '..', '..', '..', 'package.json'), 'utf8'),
  ) as unknown;
  assert.deepEqual(readPiPackages(manifest), [{ name: 'meter', source: METER_SOURCE, default: true }]);
});

type Sandbox = {
  home: string;
  install: (extra?: string[], env?: Record<string, string>) => ReturnType<typeof runCli>;
};

function withSandbox(label: string, body: (sandbox: Sandbox) => void): void {
  const root = tempDir(label);
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    body({
      home,
      install: (extra = [], env = {}) =>
        runCli([...installArgs(fx, home, project), ...extra], cliEnv(home, env)),
    });
  } finally {
    cleanup(root);
  }
}

test('cli packages: an authorised install runs pi install, again on a repeat run', () => {
  withSandbox('packages-default', ({ home, install }) => {
    const first = install([]);
    assert.equal(first.code, 0, first.stdout);
    assert.match(first.stdout, /^package meter: installed /m);
    assert.deepEqual(piCalls(home), [`install ${METER_SOURCE}`]);

    const repeat = install([]);
    assert.equal(repeat.code, 0, repeat.stdout);
    assert.equal(piCalls(home).length, 2, 'a no-change run still brings the package up to date');
    assert.equal(fs.existsSync(path.join(home, CHOICES)), false, 'defaults are not saved');
  });
});

test('cli packages: pi is pointed at the target home', () => {
  withSandbox('packages-home', ({ home, install }) => {
    assert.equal(install([], { PI_CODING_AGENT_DIR: '/somewhere/else' }).code, 0);
    assert.equal(
      fs.readFileSync(path.join(stubBin(home), 'pi-env'), 'utf8').trim(),
      `${home} ${path.join(home, '.pi', 'agent')}`,
    );
  });
});

test('cli packages: --without removes once, is remembered, and --with brings it back', () => {
  withSandbox('packages-choice', ({ home, install }) => {
    const off = install(['--without', 'meter']);
    assert.equal(off.code, 0, off.stdout);
    assert.deepEqual(piCalls(home), [`remove ${METER_SOURCE}`]);

    const later = install([]);
    assert.match(later.stdout, /^package meter: off$/m);
    assert.equal(piCalls(home).length, 1, 'a remembered choice runs nothing');

    const on = install(['--with', 'meter']);
    assert.equal(on.code, 0, on.stdout);
    assert.equal(piCalls(home).at(-1), `install ${METER_SOURCE}`);
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(home, CHOICES), 'utf8')), { meter: true });
  });
});

test('cli packages: a failing pi install fails the run, after the framework is in place', () => {
  withSandbox('packages-fail', ({ home, install }) => {
    const run = install([], { PI_STUB_EXIT: '1' });
    assert.equal(run.code, EXIT_CODES.fetch, run.stdout);
    assert.match(run.stdout, /pi install .* failed: stub says no/);
    assert.ok(fs.existsSync(path.join(home, '.pi/agent/orch/framework/.planning/orch/roles')));
  });
});

test('cli packages: a failing pi remove is reported and does not fail the run', () => {
  withSandbox('packages-remove-fail', ({ install }) => {
    const run = install(['--without', 'meter'], { PI_STUB_EXIT: '1' });
    assert.equal(run.code, 0, run.stdout);
    assert.match(run.stdout, /^package meter: not removed: stub says no$/m);
  });
});

test('cli packages: no pi on PATH is a prerequisite error', () => {
  withSandbox('packages-no-pi', ({ home, install }) => {
    // A PATH holding only what the installer needs, so no real pi can be found.
    const bin = stubBin(home);
    fs.rmSync(path.join(bin, 'pi'));
    fs.symlinkSync(process.execPath, path.join(bin, 'node'));
    fs.symlinkSync(path.join(findOnPath('git') ?? '/usr/bin', 'git'), path.join(bin, 'git'));
    const run = install([], {
      PATH: [bin, path.join(home, '.local', 'bin'), '/bin'].join(path.delimiter),
    });
    assert.equal(run.code, EXIT_CODES.prerequisite, run.stdout);
    assert.match(run.stdout, /pi is not on PATH/);
  });
});

test('cli packages: a bad choice is a usage error that writes nothing', () => {
  withSandbox('packages-usage', ({ home, install }) => {
    const cases: Array<[string[], RegExp]> = [
      [['--without', 'nope'], /unknown package "nope"; expected one of meter/],
      [['--with', 'meter', '--without', 'meter'], /both --with and --without/],
    ];
    for (const [extra, message] of cases) {
      const run = install(extra);
      assert.equal(run.code, EXIT_CODES.usage, run.stdout);
      assert.match(run.stdout, message);
    }
    assert.equal(fs.existsSync(path.join(home, '.pi')), false);
  });
});
