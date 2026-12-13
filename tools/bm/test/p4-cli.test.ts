// P4 tests: the command line itself — the two verbs, the option surface, the
// report, and the exit codes. Every case drives the real CLI in a subprocess,
// because these acceptance rows are stated as runs, not as calls.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import test from 'node:test';
import { parseArgs, usage } from '../cli.ts';
import { EXIT_CODES } from '../util.ts';
import {
  checkArgs,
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
const ORCH = path.join(FRAMEWORK_HOME, '.planning/orch');
const EXTENSIONS = '.pi/agent/extensions';
const SHA_LINE = /^sha=([0-9a-f]{12}) \(([0-9a-f]{40})\)$/m;

const METADATA_LINES = /^(bm |remote=|ref=|home=|project=|sha=|error \(|prerequisite missing)/;

// The report lines, without the run metadata every invocation prints first.
function reportLines(stdout: string): string[] {
  return stdout
    .split('\n')
    .filter((line) => line !== '' && !METADATA_LINES.test(line));
}

test('cli: --help prints the usage, says nothing about a sha, and lists every exit code', () => {
  const { code, stdout, stderr } = runCli(['--help'], cliEnv(os.tmpdir()));
  assert.equal(code, 0, stderr);
  assert.equal(stderr, '');
  const lines = stdout.split('\n');
  assert.equal(lines[0], 'bm — install and check the orch framework payload from a git remote');
  assert.ok(lines.includes('usage:'));
  assert.ok(lines.includes('  bm --help'));
  assert.ok(lines.some((line) => line.includes('bm install --identity <recorded|current-ref>')));
  assert.ok(lines.some((line) => line.includes('bm check   --identity <recorded|current-ref>')));
  assert.ok(lines.includes('exit codes:'));
  for (const [kind, value] of Object.entries(EXIT_CODES)) {
    assert.ok(
      lines.includes(`  ${String(value).padStart(2)}  ${kind}`),
      `usage lists exit code ${value} for ${kind}`,
    );
  }
  assert.equal(stdout.includes('sha='), false, 'help resolves no ref, so it prints no sha');
});

test('cli: -h and the help verb print the same usage as --help', () => {
  const expected = usage().join('\n') + '\n';
  for (const argv of [['-h'], ['help']]) {
    const run = runCli(argv, cliEnv(os.tmpdir()));
    assert.equal(run.code, 0, run.stderr);
    assert.equal(run.stdout, expected, `${argv[0]} prints the usage verbatim`);
  }
});

test('cli: no verb is a usage error that still reports sha=unresolved and the usage', () => {
  const { code, stdout } = runCli([], cliEnv(os.tmpdir()));
  assert.equal(code, EXIT_CODES.usage);
  const lines = stdout.split('\n');
  assert.equal(lines[0], 'bm: no verb given');
  assert.equal(lines[1], 'sha=unresolved');
  assert.equal(lines[2], '');
  assert.deepEqual(lines.slice(3, -1), usage());
});

test('cli: an unknown verb, an unknown option, and a flag without a value are usage errors', () => {
  const cases: Array<[string[], RegExp]> = [
    [['frobnicate'], /^bm: unknown verb "frobnicate"; expected install, check, init, diff or upgrade$/],
    [['install', '--nonsense'], /^bm: unknown option "--nonsense"$/],
    [['install', '--remote'], /^bm: --remote needs a value$/],
    [['install', '--remote', '--ref', 'main'], /^bm: --remote needs a value$/],
  ];
  for (const [argv, message] of cases) {
    const { code, stdout } = runCli(argv, cliEnv(os.tmpdir()));
    assert.equal(code, EXIT_CODES.usage, `${argv.join(' ')} is refused`);
    const lines = stdout.split('\n');
    assert.match(lines[0], message);
    assert.equal(lines[1], 'sha=unresolved');
  }
});

test('cli: --identity is required and only accepts the two documented modes', () => {
  const missing = runCli(['install'], cliEnv(os.tmpdir()));
  assert.equal(missing.code, EXIT_CODES.usage);
  assert.match(missing.stdout.split('\n')[0], /^bm: --identity is required/);
  assert.match(missing.stdout.split('\n')[0], /Gate 2/);

  const wrong = runCli(['check', '--identity', 'latest'], cliEnv(os.tmpdir()));
  assert.equal(wrong.code, EXIT_CODES.usage);
  const first = wrong.stdout.split('\n')[0];
  assert.match(first, /^bm: unknown identity "latest"; expected one of recorded, current-ref$/);
});

test('cli: an unresolvable ref reports sha=unresolved, the reason, and writes nothing', () => {
  const root = tempDir('cli-unresolvable');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const homeBefore = hashTree(home);
    const projectBefore = hashTree(project);
    // An unknown ref and an unreachable remote: both fail before anything is written.
    for (const argv of [
      installArgs(fx, home, project).map((arg) => (arg === 'main' ? 'no-such-ref' : arg)),
      installArgs(fx, home, project).map((arg) =>
        arg === fx.bare ? path.join(root, 'src', 'missing-remote.git') : arg,
      ),
    ]) {
      const run = runCli(argv, cliEnv(home));
      assert.equal(run.code, EXIT_CODES.fetch, run.stdout);
      const lines = run.stdout.split('\n');
      assert.match(lines[0], /^bm install identity=current-ref$/);
      assert.equal(
        lines.find((line) => line.startsWith('sha=')),
        'sha=unresolved',
      );
      assert.match(run.stdout, /^error \(fetch\): /m);
      // No resolved ref is printed as a sha, so nothing can be mistaken for one.
      assert.equal(SHA_LINE.test(run.stdout), false, 'an unresolved run prints no sha line');
    }
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
    assert.deepEqual(diffHashes(projectBefore, hashTree(project)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: a refused prerequisite stops before the ref is resolved and prints no sha', () => {
  // A PATH with node but without git: the tool cannot resolve the ref at all.
  const nodeOnly = { PATH: path.dirname(process.execPath) };
  const root = tempDir('cli-prerequisite');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const run = runCli(checkArgs(fx, home, project), cliEnv(home, nodeOnly));
    assert.equal(run.code, EXIT_CODES.prerequisite, run.stdout);
    assert.match(run.stdout, /^prerequisite missing: git$/m);
    assert.match(run.stdout, /^sha=unresolved$/m);
    assert.equal(fs.existsSync(path.join(home, FRAMEWORK_HOME)), false);
  } finally {
    cleanup(root);
  }
});

test('cli: --fault before-checkout fails the fetch, prints the sha, and removes its staging', () => {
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
    const resolved = SHA_LINE.exec(run.stdout);
    assert.notEqual(resolved, null, 'a run that resolved the ref prints the short sha');
    assert.match(run.stdout, /^error \(fetch\): fault injection: aborting [0-9a-f]{12} before the fetch completes$/m);
    assert.deepEqual(fs.readdirSync(tmp), [], 'the staging directory is removed on the failure path');
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: check on a fresh home reports every root absent, exits drift, and writes nothing', () => {
  const root = tempDir('cli-check-fresh');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const homeBefore = hashTree(home);
    const projectBefore = hashTree(project);
    const run = runCli(checkArgs(fx, home, project), cliEnv(home));
    assert.equal(run.code, EXIT_CODES.drift, run.stdout);
    const report = reportLines(run.stdout);
    assert.match(report[report.length - 1] ?? '', /^check: fail sha=[0-9a-f]{12} identity=current-ref exit=4$/);
    // §3's owned roots: roles, skills, and the gated extensions root.
    // The helper scripts are files inside the roles root, not a root of their own.
    for (const id of ['roles', 'skills', 'extensions']) {
      assert.ok(
        report.some((line) => line.startsWith(`root ${id}: absent `)),
        `check names ${id} as absent`,
      );
    }
    const rolesMissing = report.find((line) => line.trimStart().startsWith('missing: ')) ?? '';
    // The list is capped at ten names, so name helpers that sort early.
    for (const helper of ['build_brief.py', 'routing_lookup.py', 'resolve_skills.py']) {
      assert.ok(rolesMissing.includes(helper), `check names the helper ${helper} as missing`);
    }
    for (const file of ['relay-lib', 'relay-template']) {
      assert.ok(
        report.some((line) => line.startsWith(`file ${file}: missing `)),
        `check names the owned file ${file} as missing`,
      );
    }
    assert.ok(report.some((line) => line.startsWith('seed routing: absent ')));
    assert.ok(report.some((line) => line.startsWith('check: prerequisites checked: git, node')));
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), [], 'check never writes');
    assert.deepEqual(diffHashes(projectBefore, hashTree(project)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: check after an install passes and names the identity it compared against', () => {
  const root = tempDir('cli-check-clean');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project), '--allow-extensions-root'];
    assert.equal(runCli(args, env).code, 0);
    const run = runCli([...checkArgs(fx, home, project), '--allow-extensions-root'], env);
    assert.equal(run.code, 0, run.stdout);
    const report = reportLines(run.stdout);
    assert.ok(
      report.some((line) => /^check: pass sha=[0-9a-f]{12} identity=current-ref exit=0$/.test(line)),
      report.join('\n'),
    );
    assert.ok(report.some((line) => line.startsWith('root roles: match ')));
    assert.ok(report.some((line) => line.startsWith('seed routing: present ')));
  } finally {
    cleanup(root);
  }
});

test('cli: check reports a drifted file and still exits drift, with no write', () => {
  const root = tempDir('cli-check-drift');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    assert.equal(runCli([...installArgs(fx, home, project), '--allow-extensions-root'], env).code, 0);
    const target = path.join(home, ORCH, 'roles/executor.md');
    fs.writeFileSync(target, '# hand edit\n');
    const homeBefore = hashTree(home);
    const run = runCli([...checkArgs(fx, home, project), '--allow-extensions-root'], env);
    assert.equal(run.code, EXIT_CODES.drift, run.stdout);
    assert.ok(reportLines(run.stdout).some((line) => line.startsWith('root roles: drift ')));
    // The check names the path and the reason it drifted; `replaced:` is install's
    // vocabulary (the plan), while check reports the comparison status.
    assert.ok(reportLines(run.stdout).some((line) => line.startsWith('  corrupt: executor.md')));
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), [], 'check never repairs anything');
  } finally {
    cleanup(root);
  }
});

test('cli: the recorded identity without a record fails the check and explains why', () => {
  const root = tempDir('cli-recorded-missing');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const recorded = [...checkArgs(fx, home, project).slice(0, -2), '--identity', 'recorded'];
    const run = runCli(recorded, env);
    assert.equal(run.code, EXIT_CODES.drift, run.stdout);
    assert.ok(
      reportLines(run.stdout).some((line) =>
        line.startsWith(`install record missing: ${path.join(home, ORCH, 'install-record.json')}`),
      ),
    );
    assert.match(reportLines(run.stdout).at(-1) ?? '', /identity=recorded exit=4$/);

    // One write under the recorded identity creates the record, and then it passes.
    const written = [...installArgs(fx, home, project), '--identity', 'recorded', '--allow-extensions-root'];
    const install = runCli(written, env);
    assert.equal(install.code, 0, install.stdout);
    assert.ok(
      reportLines(install.stdout).includes(`record: ${path.join(home, ORCH, 'install-record.json')}`),
      install.stdout,
    );
    const after = runCli(recorded, env);
    assert.equal(after.code, 0, after.stdout);
    assert.ok(reportLines(after.stdout).some((line) => line.startsWith('install record: sha=')));
  } finally {
    cleanup(root);
  }
});

test('cli: the deferred gated root is reported and left absent without --allow-extensions-root', () => {
  const root = tempDir('cli-deferred');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const run = runCli(installArgs(fx, home, project), env);
    assert.equal(run.code, 0, run.stdout);
    const report = reportLines(run.stdout);
    assert.ok(
      report.includes(
        `deferred: ${path.join(home, EXTENSIONS)} (gated root, no authority given)`,
      ),
      run.stdout,
    );
    assert.ok(report.some((line) => line.startsWith('root roles: created ')));
    assert.equal(fs.existsSync(path.join(home, EXTENSIONS)), false, 'the gated root is never written');
    assert.ok(fs.existsSync(path.join(home, ORCH, 'roles/orchestrator.md')));

    // The same run with the wrong authority still reports the drift on check.
    const check = runCli(checkArgs(fx, home, project), env);
    assert.equal(check.code, EXIT_CODES.drift, check.stdout);
    assert.match(check.stdout, /a gated root is not installed; install needs --allow-extensions-root/);
  } finally {
    cleanup(root);
  }
});

test('cli: a second identical install changes no file and says so', () => {
  const root = tempDir('cli-idempotent');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project), '--allow-extensions-root'];
    assert.equal(runCli(args, env).code, 0);
    const homeBefore = hashTree(home);
    const projectBefore = hashTree(project);
    const second = runCli(args, env);
    assert.equal(second.code, 0, second.stdout);
    assert.match(second.stdout, /^install: no changes; every owned destination matches sha=[0-9a-f]{12}$/m);
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), []);
    assert.deepEqual(diffHashes(projectBefore, hashTree(project)), []);
  } finally {
    cleanup(root);
  }
});

test('cli: a foreign file in the extensions root blocks install and nothing is written', () => {
  const root = tempDir('cli-foreign');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const rogue = path.join(home, EXTENSIONS, 'rogue/index.ts');
    fs.mkdirSync(path.dirname(rogue), { recursive: true });
    fs.writeFileSync(rogue, 'export const rogue = 1;\n');
    const homeBefore = hashTree(home);
    const run = runCli([...installArgs(fx, home, project), '--allow-extensions-root'], cliEnv(home));
    assert.equal(run.code, EXIT_CODES.foreign, run.stdout);
    const report = reportLines(run.stdout);
    assert.ok(
      report.some((line) => line.startsWith(`blocked (foreign): `)),
      run.stdout,
    );
    assert.match(report.at(-1) ?? '', /^install: blocked sha=[0-9a-f]{12} exit=5$/);
    assert.deepEqual(diffHashes(homeBefore, hashTree(home)), [], 'a blocked plan writes nothing');
    assert.equal(fs.readFileSync(rogue, 'utf8'), 'export const rogue = 1;\n');
    assert.equal(fs.existsSync(path.join(home, FRAMEWORK_HOME)), false);
  } finally {
    cleanup(root);
  }
});

test('cli: an extension loaded twice in the project is reported as a duplicate', () => {
  const root = tempDir('cli-duplicate');
  try {
    const fx = makeRemote(path.join(root, 'src'));
    const home = makeHome(root);
    const project = makeProject(root);
    const env = cliEnv(home);
    const args = [...installArgs(fx, home, project), '--allow-extensions-root'];
    assert.equal(runCli(args, env).code, 0);
    const duplicate = path.join(project, '.pi/extensions/alpha/index.ts');
    fs.mkdirSync(path.dirname(duplicate), { recursive: true });
    fs.writeFileSync(duplicate, 'export const alpha = 2;\n');
    const run = runCli([...checkArgs(fx, home, project), '--allow-extensions-root'], env);
    assert.equal(run.code, EXIT_CODES.duplicate, run.stdout);
    assert.ok(
      reportLines(run.stdout).some((line) =>
        line.startsWith(
          `duplicate extension alpha: ${path.join(home, EXTENSIONS, 'alpha')} and ${path.join(project, '.pi/extensions/alpha')} would both load`,
        ),
      ),
      run.stdout,
    );
    assert.match(reportLines(run.stdout).at(-1) ?? '', /exit=6$/);
  } finally {
    cleanup(root);
  }
});

test('cli: parseArgs fills the documented defaults and refuses before it touches the disk', () => {
  const help = parseArgs(['--help']);
  assert.equal(help.help, true, 'help does not require a verb or an identity');

  const install = parseArgs(['install', '--identity', 'recorded']);
  assert.equal(install.help, false);
  assert.equal(install.identity, 'recorded');
  assert.equal(install.ref, 'main');
  assert.equal(install.home, os.homedir());
  assert.equal(install.project, process.cwd());
  assert.equal(install.allowExtensionsRoot, false, 'the gated root needs explicit authority');
  assert.equal(install.keepOldCopies, false);
  assert.equal(install.fault, null);

  const explicit = parseArgs([
    'check',
    '--identity',
    'current-ref',
    '--remote',
    '/tmp/remote.git',
    '--ref',
    'v2',
    '--home',
    '/tmp/home',
    '--project',
    '/tmp/project',
    '--allow-extensions-root',
    '--keep-old',
    '--fault',
    'after-resolve',
  ]);
  assert.deepEqual(
    [explicit.identity, explicit.remote, explicit.ref, explicit.home, explicit.project],
    ['current-ref', '/tmp/remote.git', 'v2', '/tmp/home', '/tmp/project'],
  );
  assert.equal(explicit.allowExtensionsRoot, true);
  assert.equal(explicit.keepOldCopies, true);
  assert.equal(explicit.fault, 'after-resolve');
});
