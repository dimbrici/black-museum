// P4 tests: the command line itself — the verbs, the option surface, the report,
// and the exit codes. Every case drives the real CLI in a subprocess, because these
// acceptance rows are stated as runs, not as calls.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import test from 'node:test';
import { parseArgs, usage } from '../cli.ts';
import { EXIT_CODES } from '../util.ts';
import {
  cleanup,
  cliEnv,
  diffHashes,
  hashTree,
  installArgs,
  makeHome,
  makeProject,
  makeRemote,
  runCli,
  tempDir,
} from './fixture.ts';

const FRAMEWORK_HOME = '.pi/agent/orch/framework';
const EXTENSIONS = '.pi/agent/extensions';

test('cli: --help prints the usage and lists every exit code', () => {
  const { code, stdout, stderr } = runCli(['--help'], cliEnv(os.tmpdir()));
  assert.equal(code, 0, stderr);
  assert.equal(stderr, '');
  const lines = stdout.split('\n');
  assert.equal(lines[0], 'bm — set up the orch framework on this machine and in your repositories');
  assert.ok(lines.includes('usage:'));
  assert.ok(lines.includes('  bm --help'));
  assert.ok(lines.some((line) => line.startsWith('  bm update ')));
  assert.ok(lines.some((line) => line.startsWith('  bm init ')));
  assert.equal(
    lines.some((line) => line.startsWith('  bm install')),
    false,
    'install is gone',
  );
  assert.ok(lines.includes('exit codes:'));
  for (const [kind, value] of Object.entries(EXIT_CODES)) {
    assert.ok(lines.includes(`  ${String(value).padStart(2)}  ${kind}`), `usage lists exit code ${value} for ${kind}`);
  }
});

test('cli: -h and the help verb print the same usage as --help', () => {
  const expected = usage().join('\n') + '\n';
  for (const argv of [['-h'], ['help']]) {
    const run = runCli(argv, cliEnv(os.tmpdir()));
    assert.equal(run.code, 0, run.stderr);
    assert.equal(run.stdout, expected, `${argv[0]} prints the usage verbatim`);
  }
});

test('cli: no verb is a usage error that prints the usage', () => {
  const { code, stdout } = runCli([], cliEnv(os.tmpdir()));
  assert.equal(code, EXIT_CODES.usage);
  const lines = stdout.split('\n');
  assert.equal(lines[0], 'bm: no verb given');
  assert.equal(lines[1], '');
  assert.deepEqual(lines.slice(2, -1), usage());
});

test('cli: an unknown verb, an unknown option, a stray flag and a flag without a value are usage errors', () => {
  const cases: Array<[string[], RegExp]> = [
    [['frobnicate'], /^bm: unknown verb "frobnicate"; expected update, init, check, upgrade, open, next, verdict or findings$/],
    [['update', '--nonsense'], /^bm: unknown option "--nonsense"$/],
    [['update', '--remote'], /^bm: --remote needs a value$/],
    [['update', '--remote', '--ref', 'main'], /^bm: --remote needs a value$/],
    [['check', '--overwrite'], /^bm: --overwrite belongs to init, not check$/],
    [['init', '--postinstall'], /^bm: --postinstall belongs to update, not init$/],
  ];
  for (const [argv, message] of cases) {
    const { code, stdout } = runCli(argv, cliEnv(os.tmpdir()));
    assert.equal(code, EXIT_CODES.usage, `${argv.join(' ')} is refused`);
    assert.match(stdout.split('\n')[0], message);
  }
});

test('cli: install and diff are gone, and the error says what replaces them', () => {
  const install = runCli(['install'], cliEnv(os.tmpdir()));
  assert.equal(install.code, EXIT_CODES.usage);
  assert.match(install.stdout.split('\n')[0], /`bm install` is now `bm update`/);
  const diff = runCli(['diff'], cliEnv(os.tmpdir()));
  assert.equal(diff.code, EXIT_CODES.usage);
  assert.match(diff.stdout.split('\n')[0], /use `bm check`/);
});

test('cli: an unresolvable ref or remote fails as a fetch error and writes nothing', () => {
  const root = tempDir('cli-unresolvable');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const homeBefore = hashTree(home);
    const projectBefore = hashTree(project);
    for (const argv of [
      installArgs(fx, home, project).map((arg) => (arg === 'main' ? 'no-such-ref' : arg)),
      installArgs(fx, home, project).map((arg) =>
        arg === fx.bare ? path.join(root, 'src', 'missing-remote.git') : arg,
      ),
    ]) {
      const run = runCli(argv, cliEnv(home));
      assert.equal(run.code, EXIT_CODES.fetch, run.stdout);
      assert.match(run.stdout, /^error \(fetch\): /m);
    }
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
    assert.deepEqual(diffHashes(projectBefore, hashTree(project)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: --fault before-checkout fails the fetch and removes its staging', () => {
  const root = tempDir('cli-fault');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const tmp = path.join(root, 'tmp');
    fs.mkdirSync(tmp, { recursive: true });
    const env = cliEnv(home, { TMPDIR: tmp });
    const homeBefore = hashTree(home);
    const run = runCli([...installArgs(fx, home, project), '--fault', 'before-checkout'], env);
    assert.equal(run.code, EXIT_CODES.fetch, run.stdout);
    assert.match(run.stdout, /^error \(fetch\): fault injection: aborting [0-9a-f]{12} before the fetch completes$/m);
    assert.deepEqual(fs.readdirSync(tmp), [], 'the staging directory is removed on the failure path');
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: a second identical update changes no file and says so', () => {
  const root = tempDir('cli-idempotent');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = installArgs(fx, home, project);
    assert.equal(runCli(args, env).code, 0);
    const homeBefore = hashTree(home);
    const second = runCli(args, env);
    assert.equal(second.code, 0, second.stdout);
    assert.match(second.stdout, /^update: no changes; the machine matches sha=[0-9a-f]{12}$/m);
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: a foreign file in the extensions root blocks update and nothing is written', () => {
  const root = tempDir('cli-foreign');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const rogue = path.join(home, EXTENSIONS, 'rogue/index.ts');
    fs.mkdirSync(path.dirname(rogue), { recursive: true });
    fs.writeFileSync(rogue, 'export const rogue = 1;\n');
    const homeBefore = hashTree(home);
    const run = runCli(installArgs(fx, home, project), cliEnv(home));
    assert.equal(run.code, EXIT_CODES.foreign, run.stdout);
    assert.match(run.stdout, /^blocked \(foreign\): /m);
    assert.match(run.stdout, /^update: blocked sha=[0-9a-f]{12} exit=5$/m);
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), [], 'a blocked plan writes nothing');
    assert.equal(fs.readFileSync(rogue, 'utf8'), 'export const rogue = 1;\n');
    assert.equal(fs.existsSync(path.join(home, FRAMEWORK_HOME)), false);
  } finally {
    cleanup(root);
  }
});

test('cli: an extension loaded twice in the project blocks update as a duplicate', () => {
  const root = tempDir('cli-duplicate');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = installArgs(fx, home, project);
    assert.equal(runCli(args, env).code, 0);
    const duplicate = path.join(project, '.pi/extensions/alpha/index.ts');
    fs.mkdirSync(path.dirname(duplicate), { recursive: true });
    fs.writeFileSync(duplicate, 'export const alpha = 2;\n');
    const run = runCli(args, env);
    assert.equal(run.code, EXIT_CODES.duplicate, run.stdout);
    assert.match(run.stdout, /^blocked \(duplicate\): .*alpha/m);
  } finally {
    cleanup(root);
  }
});

test('cli: parseArgs fills the documented defaults and refuses before it touches the disk', () => {
  const help = parseArgs(['--help']);
  assert.equal(help.help, true, 'help does not require a verb');

  const update = parseArgs(['update']);
  assert.equal(update.help, false);
  assert.equal(update.ref, 'main');
  assert.equal(update.home, os.homedir());
  assert.equal(update.project, process.cwd());
  assert.equal(update.postinstall, false);
  assert.equal(update.keepOldCopies, false);
  assert.equal(update.fault, null);

  const explicit = parseArgs([
    'update',
    '--remote',
    '/tmp/remote.git',
    '--ref',
    'v2',
    '--home',
    '/tmp/home',
    '--project',
    '/tmp/project',
    '--postinstall',
    '--keep-old',
    '--fault',
    'before-checkout',
  ]);
  assert.deepEqual(
    [explicit.remote, explicit.ref, explicit.home, explicit.project],
    ['/tmp/remote.git', 'v2', '/tmp/home', '/tmp/project'],
  );
  assert.equal(explicit.postinstall, true);
  assert.equal(explicit.keepOldCopies, true);
  assert.equal(explicit.fault, 'before-checkout');
});
