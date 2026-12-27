// The published package is a real, self-contained copy: payload parity with a git
// root, no link back to any checkout.
//
// `npm pack` runs prepack (esbuild bundle plus the framework marker) and postpack
// (marker removal) against an isolated working copy, so the real checkout never gets
// a dist/ or a marker while other test files run. The tarball is installed globally
// into a temporary prefix and driven from there, then the tarball and the working
// copy are deleted before the installed copy is checked again. Needs npm and the
// esbuild devDependency; skipped when node_modules/esbuild is absent, except in CI
// (CI set), where a missing devDependency fails instead of passing vacuously.

import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as http from 'node:http';
import * as path from 'node:path';
import test from 'node:test';
import { collectRepoPayload } from '../map.ts';
import {
  REPO_ROOT,
  cleanup,
  cliEnv,
  hashTree,
  makeRepoProject,
  tempDir,
} from './fixture.ts';

type Sh = { code: number; stdout: string; stderr: string };

function sh(cmd: string, args: string[], opts: { cwd?: string; env?: NodeJS.ProcessEnv } = {}): Sh {
  const result = spawnSync(cmd, args, { cwd: opts.cwd, env: opts.env, encoding: 'utf8' });
  return { code: result.status ?? -1, stdout: result.stdout ?? '', stderr: result.stderr ?? '' };
}

function shAsync(cmd: string, args: string[], opts: { cwd?: string; env?: NodeJS.ProcessEnv } = {}): Promise<Sh> {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { cwd: opts.cwd, env: opts.env });
    let stdout = '';
    let stderr = '';
    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (chunk: string) => {
      stdout += chunk;
    });
    child.stderr.on('data', (chunk: string) => {
      stderr += chunk;
    });
    child.on('error', reject);
    child.on('close', (code) => resolve({ code: code ?? -1, stdout, stderr }));
  });
}

function ok(result: Sh, what: string): void {
  assert.equal(result.code, 0, `${what} exited ${result.code}:\n${result.stdout}\n${result.stderr}`);
}

function copyWorkingTree(dest: string): void {
  const listed = sh(
    'git',
    ['-C', REPO_ROOT, 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
    { env: GIT_ENV },
  );
  ok(listed, 'git ls-files');
  const files = listed.stdout
    .split('\0')
    .filter((rel) => rel !== '')
    .filter((rel) => fs.existsSync(path.join(REPO_ROOT, rel)));
  for (const rel of files) {
    const src = path.join(REPO_ROOT, rel);
    const target = path.join(dest, rel);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.copyFileSync(src, target);
    fs.chmodSync(target, fs.statSync(src).mode);
  }
  fs.symlinkSync(path.join(REPO_ROOT, 'node_modules'), path.join(dest, 'node_modules'), 'dir');
}

const GIT_ENV: NodeJS.ProcessEnv = {
  ...process.env,
  GIT_CONFIG_GLOBAL: '/dev/null',
  GIT_CONFIG_SYSTEM: '/dev/null',
  GIT_AUTHOR_NAME: 'bm test',
  GIT_AUTHOR_EMAIL: 'bm-test@example.com',
  GIT_COMMITTER_NAME: 'bm test',
  GIT_COMMITTER_EMAIL: 'bm-test@example.com',
};

const PACK_ENV: NodeJS.ProcessEnv = {
  ...GIT_ENV,
  npm_config_audit: 'false',
  npm_config_fund: 'false',
  npm_config_update_notifier: 'false',
};

const ESBUILD = path.join(REPO_ROOT, 'node_modules', 'esbuild');
const MISSING = !fs.existsSync(ESBUILD);
const SKIP = MISSING && !process.env.CI ? 'node_modules/esbuild is absent; run npm ci to build and pack the package' : false;

type PackInfo = { filename: string; files: Array<{ path: string }> };

// npm may print prepack output ahead of the JSON document, so the document starts at
// the first line that opens with '[' and ends at the last line that closes with ']'.
function parsePackJson(stdout: string): PackInfo[] {
  if (stdout.startsWith('[')) return JSON.parse(stdout) as PackInfo[];
  const lines = stdout.split('\n');
  const start = lines.findIndex((line) => line.startsWith('['));
  const end = lines.findLastIndex((line) => line.startsWith(']'));
  assert.ok(start >= 0 && end >= start, `no JSON document in npm pack output:\n${stdout}`);
  return JSON.parse(lines.slice(start, end + 1).join('\n')) as PackInfo[];
}

function packTarball(copy: string, out: string, label = 'npm pack'): { info: PackInfo; tgz: string } {
  const packed = sh('npm', ['pack', '--json', '--pack-destination', out], { cwd: copy, env: PACK_ENV });
  ok(packed, label);
  const [info] = parsePackJson(packed.stdout);
  assert.ok(info, `npm pack reported no tarball:\n${packed.stdout}`);
  return { info, tgz: path.join(out, info.filename) };
}

test('pack: the tarball installs a real copy that runs with no checkout behind it', {
  skip: SKIP,
  timeout: 300_000,
}, () => {
  assert.ok(!MISSING, 'node_modules/esbuild is absent in CI; run npm ci before npm test');
  const root = tempDir('pack');
  try {
    // Step 1: an isolated working copy of every tracked and unignored file.
    const copy = path.join(root, 'work');
    copyWorkingTree(copy);

    ok(sh('git', ['init', '-q', '--initial-branch=main'], { cwd: copy, env: GIT_ENV }), 'git init');
    ok(sh('git', ['add', '-A'], { cwd: copy, env: GIT_ENV }), 'git add');
    ok(sh('git', ['commit', '-q', '-m', 'pack-test'], { cwd: copy, env: GIT_ENV }), 'git commit');
    const sha = sh('git', ['-C', copy, 'rev-parse', 'HEAD'], { env: GIT_ENV });
    ok(sha, 'git rev-parse');
    const headSha = sha.stdout.trim();

    // Step 2: pack. prepack writes the marker and dist/; postpack removes the marker.
    const out = path.join(root, 'out');
    fs.mkdirSync(out, { recursive: true });
    const { info, tgz } = packTarball(copy, out);
    const packedPaths = new Set(info.files.map((f) => f.path));

    // Step 3: tarball contents match the repo-mode payload exactly.
    const payload = collectRepoPayload(copy).map((f) => f.sourcePath);
    assert.ok(payload.length > 0, 'the payload is not empty');
    for (const rel of payload) {
      assert.ok(packedPaths.has(rel), `payload file ${rel} is missing from the tarball`);
    }
    assert.ok(packedPaths.has('dist/bm.js'), 'the tarball ships dist/bm.js');
    assert.ok(packedPaths.has('.bm-framework.json'), 'the tarball ships the framework marker');
    assert.ok(packedPaths.has('package.json'), 'the tarball ships package.json');
    assert.deepEqual(
      [...packedPaths].filter((p) => p.startsWith('framework/')).sort(),
      [...payload].sort(),
      'the package ships exactly the repo-mode payload under framework/',
    );
    assert.ok(packedPaths.has('pi-extensions/orch-dispatch.ts'), 'the tarball ships the pi extensions the install sets up');
    for (const prefix of ['tools/', 'docs/', 'node_modules/']) {
      const leaked = [...packedPaths].filter((p) => p.startsWith(prefix));
      assert.deepEqual(leaked, [], `the tarball ships nothing under ${prefix}`);
    }
    const testFiles = [...packedPaths].filter((p) => /\.test\.|(^|\/)tests?\/|(^|\/)test_[^/]*\.py$/.test(p));
    assert.deepEqual(testFiles, [], 'the tarball ships no test files');
    assert.ok(
      !fs.existsSync(path.join(copy, '.bm-framework.json')),
      'postpack removed the marker from the working copy',
    );

    // Step 4: global install into a temporary prefix, as a real copy.
    const prefix = path.join(root, 'prefix');
    // The install sets the machine up (postinstall), so it gets a home of its own.
    const home = path.join(root, 'home');
    fs.mkdirSync(home, { recursive: true });
    ok(
      sh('npm', ['i', '-g', '--prefix', prefix, '--no-audit', '--no-fund', tgz], { env: { ...PACK_ENV, HOME: home } }),
      'npm i -g',
    );
    const pkgDir = path.join(prefix, 'lib', 'node_modules', '@dimbrici', 'bm');
    assert.equal(fs.lstatSync(pkgDir).isSymbolicLink(), false, 'a real copy, not a link to a folder');
    assert.ok(fs.lstatSync(pkgDir).isDirectory(), 'a real copy, not a link to a folder');
    const marker = JSON.parse(fs.readFileSync(path.join(pkgDir, '.bm-framework.json'), 'utf8')) as {
      schemaVersion?: number;
      sha?: string;
      shortSha?: string;
    };
    assert.equal(marker.sha, headSha, 'the installed marker names the packed commit');
    assert.equal(marker.schemaVersion, 1, 'the installed marker has schemaVersion 1');
    assert.ok(marker.shortSha, 'the installed marker carries a shortSha');
    const shortSha = marker.shortSha as string;
    const bin = path.join(prefix, 'bin', 'bm');

    // Step 5: run the installed bin (`cliEnv` already puts node's directory first on PATH).
    const env = cliEnv(home);

    const help = sh(bin, ['--help'], { env });
    ok(help, 'bm --help');
    assert.ok(help.stdout.startsWith('bm — '), `bm --help starts with the banner: ${help.stdout}`);

    const version = sh(bin, ['--version'], { env });
    ok(version, 'bm --version');
    const pkgVersion = (JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package.json'), 'utf8')) as { version: string })
      .version;
    assert.equal(version.stdout.trim(), `${pkgVersion} (${shortSha})`, 'bm --version names the package and commit');

    // The install itself set the machine up: no `bm update` was run by hand.
    const homeOrch = path.join(home, '.pi', 'agent', 'orch', 'framework', '.planning', 'orch');
    assert.ok(fs.existsSync(path.join(homeOrch, 'roles', 'orchestrator.md')), 'postinstall put the framework in the home');
    assert.ok(fs.existsSync(path.join(home, '.pi', 'agent', 'extensions', 'orch-dispatch.ts')), 'postinstall put the pi extensions in the home');
    assert.ok(
      JSON.parse(fs.readFileSync(path.join(home, '.pi', 'agent', 'models.json'), 'utf8')).providers['github-copilot'],
      'postinstall wrote the provider overrides',
    );

    const projectA = makeRepoProject(path.join(root, 'project-a'));
    const dry = sh(bin, ['init', '--project', projectA, '--dry-run'], { env });
    ok(dry, 'bm init --dry-run');
    assert.ok(dry.stdout.includes(`sha=${shortSha}`), `dry run names the installed commit: ${dry.stdout}`);
    assert.ok(!fs.existsSync(path.join(projectA, '.planning')), 'a dry run writes nothing');

    const init = sh(bin, ['init', '--project', projectA], { env });
    ok(init, 'bm init');
    assert.ok(init.stdout.includes('machine: setup matches'), `init finds the machine already set up: ${init.stdout}`);
    assert.equal(
      fs.readlinkSync(path.join(projectA, '.planning', 'orch', 'skills')),
      path.join(homeOrch, 'skills'),
      'the repository links to the home instead of copying',
    );

    // The bundle holds the engine too. It asks the installed helpers, which know no T9.
    const gate = sh(bin, ['next', 'T9'], { env, cwd: projectA });
    assert.equal(gate.code, 8, gate.stdout);
    assert.match(gate.stdout, /^error \(guard\): /);

    // Step 6: payload parity with a git root. The same framework, read from the
    // checkout, lays down the same framework files in a home of its own.
    const home2 = path.join(root, 'home2');
    fs.mkdirSync(home2, { recursive: true });
    const stub = path.join(root, 'stub-bin');
    fs.mkdirSync(stub, { recursive: true });
    fs.writeFileSync(path.join(stub, 'pi'), '#!/bin/sh\nexit 0\n', { mode: 0o755 });
    const checkoutEnv = cliEnv(home2);
    checkoutEnv.PATH = `${stub}${path.delimiter}${checkoutEnv.PATH}`;
    const checkout = spawnSync(
      process.execPath,
      [path.join(copy, 'tools', 'bm', 'cli.ts'), 'update', '--framework', copy, '--home', home2],
      { cwd: copy, env: checkoutEnv, encoding: 'utf8' },
    );
    assert.equal(checkout.status, 0, `checkout update failed:\n${checkout.stdout}\n${checkout.stderr}`);
    const frameworkA = hashTree(path.join(home, '.pi', 'agent', 'orch'));
    const frameworkB = hashTree(path.join(home2, '.pi', 'agent', 'orch'));
    assert.ok(frameworkA.size > 0, 'the installed package wrote a framework');
    for (const rel of frameworkA.keys()) {
      assert.ok(!rel.endsWith('.bm-framework.json'), `the marker never becomes a payload path: ${rel}`);
    }
    // The install record holds the time of the install, so it is compared without that.
    const recordRel = 'framework/.planning/orch/install-record.json';
    const recordOf = (base: string) => {
      const { installedAt, ...rest } = JSON.parse(fs.readFileSync(path.join(base, '.pi', 'agent', 'orch', recordRel), 'utf8'));
      assert.ok(installedAt, 'the record says when it was written');
      return rest;
    };
    assert.deepEqual(recordOf(home), recordOf(home2), 'both record the same installed files');
    frameworkA.delete(recordRel);
    frameworkB.delete(recordRel);
    assert.deepEqual(
      [...frameworkA.entries()],
      [...frameworkB.entries()],
      'installed package and git root set up byte-identical frameworks',
    );

    // Step 7: no link back. The tarball and the working copy are gone; the installed
    // copy still checks clean.
    fs.rmSync(tgz);
    fs.rmSync(copy, { recursive: true, force: true });
    const check = sh(bin, ['check', '--project', projectA], { env });
    ok(check, 'bm check after the tarball and working copy are removed');
    assert.match(check.stdout, /^check: pass /m, 'the installed copy works with the tarball and the working copy gone');
  } finally {
    cleanup(root);
  }
});

test('pack: installed bm upgrade updates in place, is idempotent, and supports --to', {
  skip: SKIP,
  timeout: 300_000,
}, async () => {
  assert.ok(!MISSING, 'node_modules/esbuild is absent in CI; run npm ci before npm test');
  const root = tempDir('pack-upgrade');
  const assets = new Map<string, Buffer>();
  const latestTag = 'v0.2.0';
  const server = http.createServer((req, res) => {
    const reqUrl = req.url ?? '';
    if (reqUrl === '/dimbrici/black-museum/releases/latest') {
      res.writeHead(302, { Location: `/dimbrici/black-museum/releases/tag/${latestTag}` });
      res.end();
      return;
    }
    const prefix = '/dimbrici/black-museum/releases/download/';
    if (reqUrl.startsWith(prefix) && reqUrl.endsWith('/bm.tgz')) {
      const tag = reqUrl.slice(prefix.length, -'/bm.tgz'.length);
      const body = assets.get(tag);
      if (body !== undefined) {
        res.writeHead(200, { 'Content-Type': 'application/gzip', 'Content-Length': String(body.length) });
        res.end(body);
        return;
      }
    }
    res.writeHead(404);
    res.end('not found');
  });

  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', () => resolve()));
  const address = server.address();
  assert.ok(address !== null && typeof address === 'object', 'server bound to a TCP port');
  const repoUrl = `http://127.0.0.1:${address.port}/dimbrici/black-museum.git`;

  try {
    const copy = path.join(root, 'work');
    copyWorkingTree(copy);
    const out = path.join(root, 'out');
    fs.mkdirSync(out, { recursive: true });

    const writePkg = (version: string) => {
      const pkgPath = path.join(copy, 'package.json');
      const manifest = JSON.parse(fs.readFileSync(pkgPath, 'utf8')) as Record<string, unknown>;
      manifest.version = version;
      manifest.repository = { type: 'git', url: `git+${repoUrl}` };
      fs.writeFileSync(pkgPath, `${JSON.stringify(manifest, null, 2)}\n`);
    };

    const commitAndPack = (version: string): { shortSha: string; tgz: string } => {
      writePkg(version);
      ok(sh('git', ['add', '-A'], { cwd: copy, env: GIT_ENV }), `git add ${version}`);
      ok(sh('git', ['commit', '-q', '-m', `release ${version}`], { cwd: copy, env: GIT_ENV }), `git commit ${version}`);
      const sha = sh('git', ['-C', copy, 'rev-parse', 'HEAD'], { env: GIT_ENV });
      ok(sha, `git rev-parse ${version}`);
      const { tgz } = packTarball(copy, out, `npm pack ${version}`);
      assets.set(`v${version}`, fs.readFileSync(tgz));
      return { shortSha: sha.stdout.trim().slice(0, 12), tgz };
    };

    ok(sh('git', ['init', '-q', '--initial-branch=main'], { cwd: copy, env: GIT_ENV }), 'git init');
    const v1 = commitAndPack('0.1.0');
    const v2 = commitAndPack('0.2.0');

    // Install v0.1.0 into a temporary global prefix.
    const prefix = path.join(root, 'prefix');
    ok(sh('npm', ['i', '-g', '--prefix', prefix, '--no-audit', '--no-fund', v1.tgz], { env: { ...PACK_ENV, HOME: path.join(root, 'home') } }), 'install 0.1.0');
    const bin = path.join(prefix, 'bin', 'bm');
    const home = path.join(root, 'home');
    fs.mkdirSync(home, { recursive: true });
    const env = cliEnv(home);

    const before = await shAsync(bin, ['--version'], { env });
    ok(before, 'bm --version before upgrade');
    assert.equal(before.stdout.trim(), `0.1.0 (${v1.shortSha})`);

    // Dry run writes nothing.
    const dry = await shAsync(bin, ['upgrade', '--dry-run'], { env });
    ok(dry, 'bm upgrade --dry-run');
    assert.match(dry.stdout, /dry-run: would upgrade 0\.1\.0 -> 0\.2\.0/);
    const stillV1 = await shAsync(bin, ['--version'], { env });
    assert.equal(stillV1.stdout.trim(), `0.1.0 (${v1.shortSha})`);

    // Real upgrade 0.1.0 -> 0.2.0.
    const upgraded = await shAsync(bin, ['upgrade'], { env });
    ok(upgraded, 'bm upgrade');
    assert.match(upgraded.stdout, new RegExp(`upgrade: upgrade complete 0\\.1\\.0 -> 0\\.2\\.0 \\(${v2.shortSha}\\)`));
    const after = await shAsync(bin, ['--version'], { env });
    assert.equal(after.stdout.trim(), `0.2.0 (${v2.shortSha})`);

    // Second run is an idempotent no-op.
    const repeat = await shAsync(bin, ['upgrade'], { env });
    ok(repeat, 'bm upgrade repeat');
    assert.match(repeat.stdout, /upgrade: already up to date \(0\.2\.0\)/);

    // Explicit --to downgrades cleanly to v0.1.0.
    const downgraded = await shAsync(bin, ['upgrade', '--to', '0.1.0'], { env });
    ok(downgraded, 'bm upgrade --to 0.1.0');
    assert.match(downgraded.stdout, new RegExp(`upgrade: downgrade complete 0\\.2\\.0 -> 0\\.1\\.0 \\(${v1.shortSha}\\)`));
    const back = await shAsync(bin, ['--version'], { env });
    assert.equal(back.stdout.trim(), `0.1.0 (${v1.shortSha})`);
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
    cleanup(root);
  }
});
