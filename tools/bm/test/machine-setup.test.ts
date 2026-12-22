// The CLI install sets the machine up once: `bm update` (run by npm's postinstall)
// puts the framework, the pi extensions, the pi packages and the provider overrides
// in the home, from the package itself and with no remote.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import {
  REPO_ROOT,
  cleanup,
  cliEnv,
  makeFrameworkRepo,
  makeHome,
  makeProject,
  piCalls,
  runCli,
  tempDir,
} from './fixture.ts';

const FRAMEWORK_HOME = '.pi/agent/orch/framework/.planning/orch';
const MODELS_JSON = '.pi/agent/models.json';

function updateArgs(framework: string, home: string, extra: string[] = []): string[] {
  return ['update', '--framework', framework, '--home', home, ...extra];
}

function setup(): { root: string; home: string; framework: string; project: string } {
  const root = tempDir('machine-setup');
  const home = makeHome(root);
  const framework = makeFrameworkRepo(path.join(root, 'fw')).repo;
  return { root, home, framework, project: makeProject(root) };
}

test('update: sets the machine up from the package, with no remote', () => {
  const { root, home, framework } = setup();
  try {
    const run = runCli(updateArgs(framework, home), cliEnv(home));
    assert.equal(run.code, 0, run.stdout + run.stderr);
    for (const rel of ['roles/orchestrator.md', 'skills/make-plan/SKILL.md', 'relay-lib.sh']) {
      assert.ok(fs.existsSync(path.join(home, FRAMEWORK_HOME, rel)), rel);
    }
    assert.ok(fs.existsSync(path.join(home, '.pi/agent/extensions/alpha/index.ts')));
    assert.match(piCalls(home).join('\n'), /^install git:github\.com\/dimbrici\/pi-meter@/m);
    assert.match(run.stdout, /^update: complete /m);
  } finally {
    cleanup(root);
  }
});

test('update: writes the provider overrides and keeps what the user already has', () => {
  const { root, home, framework } = setup();
  try {
    const target = path.join(home, MODELS_JSON);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(
      target,
      JSON.stringify({ providers: { openai: { baseUrl: 'mine' }, 'github-copilot': { modelOverrides: { 'claude-haiku-5.5': { compat: { supportsStrictTools: true } } } } } }),
    );
    assert.equal(runCli(updateArgs(framework, home), cliEnv(home)).code, 0);
    const written = JSON.parse(fs.readFileSync(target, 'utf8'));
    assert.equal(written.providers.openai.baseUrl, 'mine');
    // The user's own value for the same key is never replaced.
    assert.equal(written.providers['github-copilot'].modelOverrides['claude-haiku-5.5'].compat.supportsStrictTools, true);
  } finally {
    cleanup(root);
  }
});

test('update: with no models.json it creates one carrying the override', () => {
  const { root, home, framework } = setup();
  try {
    assert.equal(runCli(updateArgs(framework, home), cliEnv(home)).code, 0);
    const written = JSON.parse(fs.readFileSync(path.join(home, MODELS_JSON), 'utf8'));
    assert.equal(written.providers['github-copilot'].modelOverrides['claude-haiku-5.5'].compat.supportsStrictTools, false);
  } finally {
    cleanup(root);
  }
});

test('update: a second run changes nothing', () => {
  const { root, home, framework } = setup();
  try {
    assert.equal(runCli(updateArgs(framework, home), cliEnv(home)).code, 0);
    const before = fs.readFileSync(path.join(home, MODELS_JSON), 'utf8');
    const second = runCli(updateArgs(framework, home), cliEnv(home));
    assert.equal(second.code, 0, second.stdout);
    assert.match(second.stdout, /^update: no changes/m);
    assert.equal(fs.readFileSync(path.join(home, MODELS_JSON), 'utf8'), before);
  } finally {
    cleanup(root);
  }
});

test('install: is gone, and the error names update', () => {
  const { root, home } = setup();
  try {
    const run = runCli(['install', '--home', home], cliEnv(home));
    assert.notEqual(run.code, 0);
    assert.match(run.stdout, /bm update/);
  } finally {
    cleanup(root);
  }
});

test('update --postinstall: a failure warns and still exits 0, so npm install succeeds', () => {
  const { root, home, framework } = setup();
  try {
    const env = cliEnv(home, { PI_STUB_EXIT: '1' });
    const loud = runCli(updateArgs(framework, home), env);
    assert.notEqual(loud.code, 0);
    const quiet = runCli(updateArgs(framework, home, ['--postinstall']), env);
    assert.equal(quiet.code, 0, quiet.stdout + quiet.stderr);
    assert.match(quiet.stdout, /bm update/);
  } finally {
    cleanup(root);
  }
});

test('package: npm runs the machine setup after install', () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package.json'), 'utf8'));
  assert.match(manifest.scripts.postinstall, /'update','--postinstall'/);
  assert.deepEqual(manifest.bm.providerOverrides[0].provider, 'github-copilot');
});
