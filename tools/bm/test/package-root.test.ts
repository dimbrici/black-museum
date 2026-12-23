// Package-root resolution, the framework default, the remote default and the
// version line, for both layouts the CLI runs from: the git checkout (where
// REPO_ROOT is the package root) and the published package (where the bundled
// dist/bm.js sits next to the package.json naming @dimbrici/bm). The published
// layout is simulated with plain directories so no build is needed.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { defaultFramework, packageRoot, parseArgs } from '../cli.ts';
import { NEEDS_CHECKOUT, REPO_ROOT, cleanup, cliEnv, runCli, tempDir } from './fixture.ts';

function writeJson(file: string, value: unknown): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(value, null, 2)}\n`);
}

test('packageRoot walks up to the package.json naming the package, skipping others', () => {
  const root = tempDir('package-root');
  try {
    const pkg = path.join(root, 'pkg');
    writeJson(path.join(pkg, 'package.json'), { name: '@dimbrici/bm', version: '9.9.9' });
    writeJson(path.join(pkg, 'tools', 'bm', 'package.json'), { private: true });
    fs.mkdirSync(path.join(pkg, 'dist'), { recursive: true });
    fs.mkdirSync(path.join(pkg, 'tools'), { recursive: true });
    fs.writeFileSync(path.join(pkg, 'tools', 'package.json'), '{not json');

    assert.equal(packageRoot(path.join(pkg, 'tools', 'bm')), pkg);
    assert.equal(packageRoot(path.join(pkg, 'dist')), pkg);
  } finally {
    cleanup(root);
  }
});

test('packageRoot throws an internal error when no package.json names the package', () => {
  const dir = tempDir('no-package');
  try {
    assert.throws(() => packageRoot(dir), { kind: 'internal' });
  } finally {
    cleanup(dir);
  }
});

test('packageRoot() with no arguments from the checkout returns the repository root', () => {
  assert.equal(packageRoot(), REPO_ROOT);
});

test('defaultFramework honours a non-empty BM_FRAMEWORK and otherwise uses the package root', () => {
  assert.equal(defaultFramework({ BM_FRAMEWORK: '/x/y' }), '/x/y');
  assert.equal(defaultFramework({ BM_FRAMEWORK: '' }), REPO_ROOT);
  assert.equal(defaultFramework({}), REPO_ROOT);
});

test('parseArgs: --framework beats BM_FRAMEWORK, which beats the package root', () => {
  const saved = process.env.BM_FRAMEWORK;
  process.env.BM_FRAMEWORK = '/from-env';
  try {
    assert.equal(parseArgs(['init', '--framework', '/explicit']).frameworkRepo, '/explicit');
    assert.equal(parseArgs(['init']).frameworkRepo, '/from-env');
  } finally {
    if (saved === undefined) delete process.env.BM_FRAMEWORK;
    else process.env.BM_FRAMEWORK = saved;
  }
});

test('--version prints the package version and the short sha, for --version and -V', { skip: NEEDS_CHECKOUT }, () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package.json'), 'utf8')) as { version: string };
  const expected = new RegExp(`^${pkg.version.replaceAll('.', '\\.')} \\([0-9a-f]{7,40}\\)\\n$`);
  const home = tempDir('version-home');
  try {
    for (const flag of ['--version', '-V']) {
      const result = runCli([flag], cliEnv(home));
      assert.equal(result.code, 0, result.stderr);
      assert.match(result.stdout, expected);
    }
  } finally {
    cleanup(home);
  }
});

test('--help still exits 0 and prints usage', () => {
  const home = tempDir('help-home');
  try {
    const result = runCli(['--help'], cliEnv(home));
    assert.equal(result.code, 0, result.stderr);
    assert.match(result.stdout, /^bm — /);
    assert.match(result.stdout, /usage:/);
  } finally {
    cleanup(home);
  }
});
