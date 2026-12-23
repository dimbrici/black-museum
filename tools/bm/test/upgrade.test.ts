// Tests for `bm upgrade`: version parsing, release URL derivation, SemVer
// comparison, install layout detection, redirect resolution, planning, and
// end-to-end upgrade orchestration.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { parseArgs } from '../cli.ts';
import {
  compareSemver,
  detectInstallLayout,
  parseReleaseBaseUrl,
  parseTargetVersion,
  planUpgrade,
  resolveLatestRelease,
  runUpgrade,
  tarballUrlFor,
  type FetchLike,
  type RunNpm,
  type UpgradeContext,
} from '../upgrade.ts';
import { EXIT_CODES, BmError, type RunResult } from '../util.ts';
import { NEEDS_CHECKOUT, cleanup, cliEnv, runCli, tempDir } from './fixture.ts';

const REPO_BASE = 'https://github.com/dimbrici/black-museum';

function matchesBmError(kind: string, pattern: RegExp) {
  return (error: unknown): boolean => {
    assert.ok(error instanceof BmError, `expected BmError, got ${String(error)}`);
    assert.equal(error.kind, kind);
    assert.match(error.message, pattern);
    return true;
  };
}

function assertBmError(fn: () => unknown, kind: string, pattern: RegExp): void {
  assert.throws(fn, matchesBmError(kind, pattern));
}

function assertBmRejects(fn: () => Promise<unknown>, kind: string, pattern: RegExp): Promise<void> {
  return assert.rejects(fn, matchesBmError(kind, pattern));
}

function fakeFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response>): FetchLike {
  return async (url, init) => handler(url, init);
}

function redirectFetch(location: string): FetchLike {
  return fakeFetch(() => new Response(null, { status: 302, headers: { location } }));
}

function okNpm(stdout = '11.0.0\n'): RunResult {
  return { code: 0, stdout, stderr: '', command: 'npm' };
}

function makeGlobalInstall(
  root: string,
  version: string,
  shortSha: string | null = 'aaaaaaaaaaaa',
  repository = `git+${REPO_BASE}.git`,
): { prefix: string; pkgRoot: string } {
  const prefix = path.join(root, 'prefix');
  const pkgRoot = path.join(prefix, 'lib', 'node_modules', '@dimbrici', 'bm');
  fs.mkdirSync(pkgRoot, { recursive: true });
  fs.writeFileSync(
    path.join(pkgRoot, 'package.json'),
    `${JSON.stringify({ name: '@dimbrici/bm', version, repository: { type: 'git', url: repository } }, null, 2)}\n`,
  );
  if (shortSha !== null) {
    fs.writeFileSync(
      path.join(pkgRoot, '.bm-framework.json'),
      `${JSON.stringify({ schemaVersion: 1, sha: shortSha.padEnd(40, '0'), shortSha }, null, 2)}\n`,
    );
  }
  return { prefix, pkgRoot };
}

function upgradeContext(
  packageRoot: string,
  overrides: Partial<UpgradeContext> = {},
): UpgradeContext {
  return {
    packageRoot,
    packageName: '@dimbrici/bm',
    target: { kind: 'latest' },
    dryRun: false,
    force: false,
    sink: () => {},
    runNpm: () => okNpm(),
    platform: 'darwin',
    ...overrides,
  };
}

test('parseTargetVersion normalizes bare and v-prefixed versions and rejects malformed input', () => {
  assert.deepEqual(parseTargetVersion('0.2.0'), { version: '0.2.0', tag: 'v0.2.0' });
  assert.deepEqual(parseTargetVersion('v0.2.0'), { version: '0.2.0', tag: 'v0.2.0' });
  assert.deepEqual(parseTargetVersion('1.2.3-rc.1'), { version: '1.2.3-rc.1', tag: 'v1.2.3-rc.1' });
  assert.deepEqual(parseTargetVersion('v1.2.3-beta.2'), { version: '1.2.3-beta.2', tag: 'v1.2.3-beta.2' });

  for (const bad of ['', 'latest', '0.2', 'v1.2.3/../../evil', 'vv0.2.0', '0.2.0+build', '1.2.3-']) {
    assertBmError(() => parseTargetVersion(bad), 'usage', /version/i);
  }
});

test('parseReleaseBaseUrl extracts clean release base URL from repository field', () => {
  assert.equal(parseReleaseBaseUrl({ type: 'git', url: `git+${REPO_BASE}.git` }), REPO_BASE);
  assert.equal(parseReleaseBaseUrl(`${REPO_BASE}/`), REPO_BASE);
  assert.equal(
    parseReleaseBaseUrl('http://127.0.0.1:4321/dimbrici/black-museum.git'),
    'http://127.0.0.1:4321/dimbrici/black-museum',
  );
  assert.equal(parseReleaseBaseUrl('http://localhost:8080/repo'), 'http://localhost:8080/repo');

  assertBmError(() => parseReleaseBaseUrl(undefined), 'prerequisite', /repository/);
  assertBmError(() => parseReleaseBaseUrl(''), 'prerequisite', /repository/);
  assertBmError(() => parseReleaseBaseUrl('not a url'), 'prerequisite', /invalid repository URL/);
  assertBmError(() => parseReleaseBaseUrl('ssh://git@example.com/a/b.git'), 'prerequisite', /https/);
  assertBmError(() => parseReleaseBaseUrl('http://example.com/a/b'), 'prerequisite', /https/);
});

test('compareSemver orders core versions and prereleases in both directions', () => {
  assert.equal(compareSemver('0.1.0', '0.1.0'), 0);
  assert.equal(compareSemver('0.1.0', '0.1.1'), -1);
  assert.equal(compareSemver('0.1.2', '0.1.1'), 1);
  assert.equal(compareSemver('0.1.0', '0.2.0'), -1);
  assert.equal(compareSemver('0.10.0', '0.2.0'), 1);
  assert.equal(compareSemver('1.0.0', '0.99.99'), 1);
  assert.equal(compareSemver('0.2.0-rc.1', '0.2.0'), -1);
  assert.equal(compareSemver('0.2.0', '0.2.0-rc.1'), 1);
  assert.equal(compareSemver('0.2.0-rc.1', '0.2.0-rc.2'), -1);
  assert.equal(compareSemver('0.2.0-rc.10', '0.2.0-rc.2'), 1);
  assert.equal(compareSemver('0.2.0-alpha', '0.2.0-beta'), -1);
  assert.equal(compareSemver('0.2.0-beta', '0.2.0-alpha'), 1);
  assert.equal(compareSemver('0.2.0-1', '0.2.0-alpha'), -1);
  assert.equal(compareSemver('0.2.0-alpha', '0.2.0-1'), 1);
  assert.equal(compareSemver('0.2.0-alpha', '0.2.0-alpha.1'), -1);
  assert.equal(compareSemver('0.2.0-alpha.1', '0.2.0-alpha'), 1);

  assertBmError(() => compareSemver('bad', '0.1.0'), 'internal', /SemVer.*"bad"/);
  assertBmError(() => compareSemver('0.1.0', 'bad'), 'internal', /SemVer.*"bad"/);
});

test('detectInstallLayout distinguishes checkout, npm link, npx, global, and local layouts', () => {
  const root = tempDir('upgrade-layout');
  try {
    const checkout = path.join(root, 'checkout');
    fs.mkdirSync(path.join(checkout, '.git'), { recursive: true });
    assert.deepEqual(detectInstallLayout(checkout, '@dimbrici/bm', 'darwin'), {
      kind: 'checkout',
      packageRoot: checkout,
    });

    // npm link: global-looking path that symlinks to a git checkout.
    const linkedPrefix = path.join(root, 'linked-prefix');
    const linkedPkg = path.join(linkedPrefix, 'lib', 'node_modules', '@dimbrici', 'bm');
    fs.mkdirSync(path.dirname(linkedPkg), { recursive: true });
    fs.symlinkSync(checkout, linkedPkg, 'dir');
    assert.deepEqual(detectInstallLayout(linkedPkg, '@dimbrici/bm', 'darwin'), {
      kind: 'checkout',
      packageRoot: linkedPkg,
    });

    // npx cache.
    const npxPkg = path.join(root, '.npm', '_npx', 'abc123', 'node_modules', '@dimbrici', 'bm');
    fs.mkdirSync(npxPkg, { recursive: true });
    assert.deepEqual(detectInstallLayout(npxPkg, '@dimbrici/bm', 'darwin'), {
      kind: 'npx',
      packageRoot: npxPkg,
    });

    // Global POSIX install.
    const globalPrefix = path.join(root, 'global-prefix');
    const globalPkg = path.join(globalPrefix, 'lib', 'node_modules', '@dimbrici', 'bm');
    fs.mkdirSync(globalPkg, { recursive: true });
    assert.deepEqual(detectInstallLayout(globalPkg, '@dimbrici/bm', 'darwin'), {
      kind: 'global',
      prefix: globalPrefix,
      packageRoot: globalPkg,
    });

    // Local project dependency on POSIX (no `lib/`).
    const project = path.join(root, 'project');
    const localPkg = path.join(project, 'node_modules', '@dimbrici', 'bm');
    fs.mkdirSync(localPkg, { recursive: true });
    assert.deepEqual(detectInstallLayout(localPkg, '@dimbrici/bm', 'darwin'), {
      kind: 'local',
      packageRoot: localPkg,
    });

    // Windows global prefix (no package.json at prefix) vs local project (has package.json).
    assert.deepEqual(detectInstallLayout(localPkg, '@dimbrici/bm', 'win32'), {
      kind: 'global',
      prefix: project,
      packageRoot: localPkg,
    });
    fs.writeFileSync(path.join(project, 'package.json'), '{"name":"consumer"}\n');
    assert.deepEqual(detectInstallLayout(localPkg, '@dimbrici/bm', 'win32'), {
      kind: 'local',
      packageRoot: localPkg,
    });
  } finally {
    cleanup(root);
  }
});

test('resolveLatestRelease parses absolute and relative redirect targets and builds tarball URLs', async () => {
  let seenUrl = '';
  let seenRedirect = '';
  const abs = await resolveLatestRelease(
    REPO_BASE,
    fakeFetch((url, init) => {
      seenUrl = url;
      seenRedirect = init?.redirect ?? '';
      return new Response(null, { status: 302, headers: { location: `${REPO_BASE}/releases/tag/v0.2.0` } });
    }),
  );
  assert.equal(seenUrl, `${REPO_BASE}/releases/latest`);
  assert.equal(seenRedirect, 'manual');
  assert.deepEqual(abs, { version: '0.2.0', tag: 'v0.2.0' });
  assert.equal(tarballUrlFor(REPO_BASE, abs.tag), `${REPO_BASE}/releases/download/v0.2.0/bm.tgz`);

  const rel = await resolveLatestRelease(
    REPO_BASE,
    redirectFetch('/dimbrici/black-museum/releases/tag/v0.3.0-rc.1'),
  );
  assert.deepEqual(rel, { version: '0.3.0-rc.1', tag: 'v0.3.0-rc.1' });
});

test('resolveLatestRelease reports fetch errors on missing releases, bad redirects, HTTP errors, and network failures', async () => {
  await assertBmRejects(
    () => resolveLatestRelease(REPO_BASE, redirectFetch(`${REPO_BASE}/releases`)),
    'fetch',
    /no releases/i,
  );
  await assertBmRejects(
    () => resolveLatestRelease(REPO_BASE, fakeFetch(() => new Response(null, { status: 404 }))),
    'fetch',
    /no releases/i,
  );
  await assertBmRejects(
    () => resolveLatestRelease(REPO_BASE, fakeFetch(() => new Response(null, { status: 503 }))),
    'fetch',
    /503/,
  );
  await assertBmRejects(
    () => resolveLatestRelease(REPO_BASE, fakeFetch(() => new Response(null, { status: 302 }))),
    'fetch',
    /location/i,
  );
  await assertBmRejects(
    () =>
      resolveLatestRelease(
        REPO_BASE,
        redirectFetch('https://evil.example/dimbrici/black-museum/releases/tag/v9.9.9'),
      ),
    'fetch',
    /cross-origin/i,
  );
  await assertBmRejects(
    () => resolveLatestRelease(REPO_BASE, redirectFetch(`${REPO_BASE}/releases/tag/vnot-semver`)),
    'fetch',
    /unexpected redirect/i,
  );
  await assertBmRejects(
    () => resolveLatestRelease(REPO_BASE, redirectFetch(`${REPO_BASE}/other`)),
    'fetch',
    /unexpected redirect/i,
  );
  await assertBmRejects(
    () =>
      resolveLatestRelease(
        REPO_BASE,
        fakeFetch(() => {
          throw new Error('ECONNREFUSED');
        }),
      ),
    'fetch',
    /ECONNREFUSED/,
  );
});

test('planUpgrade decides upgrade, up-to-date, ahead, downgrade, and forced reinstall', () => {
  assert.deepEqual(
    planUpgrade({ currentVersion: '0.1.0', targetVersion: '0.2.0', explicitTarget: false, force: false }),
    { kind: 'install', direction: 'upgrade' },
  );
  assert.deepEqual(
    planUpgrade({ currentVersion: '0.2.0', targetVersion: '0.2.0', explicitTarget: false, force: false }),
    { kind: 'up-to-date', reason: 'same' },
  );
  assert.deepEqual(
    planUpgrade({ currentVersion: '0.3.0', targetVersion: '0.2.0', explicitTarget: false, force: false }),
    { kind: 'up-to-date', reason: 'ahead' },
  );
  assert.deepEqual(
    planUpgrade({ currentVersion: '0.3.0', targetVersion: '0.2.0', explicitTarget: true, force: false }),
    { kind: 'install', direction: 'downgrade' },
  );
  assert.deepEqual(
    planUpgrade({ currentVersion: '0.3.0', targetVersion: '0.2.0', explicitTarget: false, force: true }),
    { kind: 'install', direction: 'downgrade' },
  );
  assert.deepEqual(
    planUpgrade({ currentVersion: '0.2.0', targetVersion: '0.2.0', explicitTarget: false, force: true }),
    { kind: 'install', direction: 'reinstall' },
  );
});

test('runUpgrade refuses old Node, non-global layouts, corrupt manifests, and missing npm before touching network', async () => {
  const root = tempDir('upgrade-prereq');
  try {
    const { pkgRoot } = makeGlobalInstall(root, '0.1.0');
    let fetched = false;
    const noFetch = fakeFetch(() => {
      fetched = true;
      return new Response(null, { status: 500 });
    });

    await assertBmRejects(
      () => runUpgrade(upgradeContext(pkgRoot, { fetch: noFetch, nodeVersion: '20.18.0' })),
      'prerequisite',
      /node >= 22/,
    );
    assert.equal(fetched, false);

    // Git checkout with package.json prints the real release install hint.
    const checkout = path.join(root, 'checkout');
    fs.mkdirSync(path.join(checkout, '.git'), { recursive: true });
    fs.writeFileSync(
      path.join(checkout, 'package.json'),
      `${JSON.stringify({ name: '@dimbrici/bm', version: '0.1.0', repository: { url: `git+${REPO_BASE}.git` } })}\n`,
    );
    await assertBmRejects(
      () => runUpgrade(upgradeContext(checkout, { fetch: noFetch })),
      'prerequisite',
      new RegExp(`git checkout.*npm i -g ${REPO_BASE.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/releases/latest/download/bm\\.tgz`),
    );

    // npx without package.json falls back to the generic install hint.
    const npxPkg = path.join(root, '_npx', 'hash', 'node_modules', '@dimbrici', 'bm');
    fs.mkdirSync(npxPkg, { recursive: true });
    await assertBmRejects(
      () => runUpgrade(upgradeContext(npxPkg, { fetch: noFetch })),
      'prerequisite',
      /npx.*npm i -g <release tarball URL>/,
    );

    // Local non-global install refused.
    const localPkg = path.join(root, 'proj', 'node_modules', '@dimbrici', 'bm');
    fs.mkdirSync(localPkg, { recursive: true });
    await assertBmRejects(
      () => runUpgrade(upgradeContext(localPkg, { fetch: noFetch })),
      'prerequisite',
      /non-global installation/,
    );

    // Corrupt or missing package.json fails with internal error (not usage).
    const badPkg = makeGlobalInstall(path.join(root, 'bad-version'), '0.1.0').pkgRoot;
    fs.writeFileSync(path.join(badPkg, 'package.json'), '{"name":"@dimbrici/bm","version":"not-semver"}\n');
    await assertBmRejects(
      () => runUpgrade(upgradeContext(badPkg, { fetch: noFetch })),
      'internal',
      /no valid version string/,
    );
    fs.writeFileSync(path.join(badPkg, 'package.json'), '"not-an-object"\n');
    await assertBmRejects(
      () => runUpgrade(upgradeContext(badPkg, { fetch: noFetch })),
      'internal',
      /cannot read package\.json/,
    );

    // Missing npm refused.
    const missingNpm: RunNpm = () => {
      throw new BmError('internal', 'cannot run npm --version: spawnSync npm ENOENT');
    };
    await assertBmRejects(
      () => runUpgrade(upgradeContext(pkgRoot, { fetch: noFetch, runNpm: missingNpm })),
      'prerequisite',
      /npm/,
    );
    assert.equal(fetched, false);
  } finally {
    cleanup(root);
  }
});

test('runUpgrade short-circuits when already up to date or ahead of latest without invoking npm install', async () => {
  const root = tempDir('upgrade-uptodate');
  try {
    const { pkgRoot } = makeGlobalInstall(root, '0.2.0', null);
    const calls: string[][] = [];
    const runNpm: RunNpm = (args) => {
      calls.push(args);
      return okNpm();
    };
    const fetchLatest = redirectFetch(`${REPO_BASE}/releases/tag/v0.2.0`);

    const lines: string[] = [];
    const same = await runUpgrade(
      upgradeContext(pkgRoot, { sink: (line) => lines.push(line), fetch: fetchLatest, runNpm }),
    );
    assert.deepEqual(same, { exitCode: 0, changed: false, previousVersion: '0.2.0', targetVersion: '0.2.0' });
    assert.deepEqual(calls, [['--version']]);
    assert.ok(lines.includes('current: 0.2.0'), lines.join('\n'));
    assert.ok(lines.some((line) => line.includes('already up to date (0.2.0)')), lines.join('\n'));

    // Ahead of latest.
    const { pkgRoot: aheadRoot } = makeGlobalInstall(path.join(root, 'ahead'), '0.3.0', 'cccccccccccc');
    const aheadLines: string[] = [];
    const ahead = await runUpgrade(
      upgradeContext(aheadRoot, { sink: (line) => aheadLines.push(line), fetch: fetchLatest, runNpm }),
    );
    assert.deepEqual(ahead, { exitCode: 0, changed: false, previousVersion: '0.3.0', targetVersion: '0.2.0' });
    assert.ok(aheadLines.some((line) => line.includes('already ahead of latest')), aheadLines.join('\n'));
  } finally {
    cleanup(root);
  }
});

test('runUpgrade --dry-run reports plan and skips npm install', async () => {
  const root = tempDir('upgrade-dry-run');
  try {
    const { prefix, pkgRoot } = makeGlobalInstall(root, '0.1.0', 'aaaaaaaaaaaa');
    const calls: string[][] = [];
    const lines: string[] = [];
    const result = await runUpgrade(
      upgradeContext(pkgRoot, {
        dryRun: true,
        sink: (line) => lines.push(line),
        fetch: redirectFetch(`${REPO_BASE}/releases/tag/v0.2.0`),
        runNpm: (args) => {
          calls.push(args);
          return okNpm();
        },
      }),
    );
    assert.deepEqual(result, { exitCode: 0, changed: false, previousVersion: '0.1.0', targetVersion: '0.2.0' });
    assert.deepEqual(calls, [['--version']]);
    const text = lines.join('\n');
    assert.ok(text.includes(`source:  ${REPO_BASE}/releases/download/v0.2.0/bm.tgz`), text);
    assert.ok(text.includes(`prefix:  ${prefix}`), text);
    assert.match(text, /dry-run: would upgrade 0\.1\.0 -> 0\.2\.0/);
  } finally {
    cleanup(root);
  }
});

test('runUpgrade executes npm i -g in the exact prefix and verifies the upgraded version', async () => {
  const root = tempDir('upgrade-apply');
  try {
    const { prefix, pkgRoot } = makeGlobalInstall(root, '0.1.0', 'aaaaaaaaaaaa');
    const calls: string[][] = [];
    const runNpm: RunNpm = (args) => {
      calls.push(args);
      if (args[0] === 'i') {
        fs.writeFileSync(
          path.join(pkgRoot, 'package.json'),
          `${JSON.stringify({ name: '@dimbrici/bm', version: '0.2.0', repository: `${REPO_BASE}.git` }, null, 2)}\n`,
        );
        fs.writeFileSync(
          path.join(pkgRoot, '.bm-framework.json'),
          `${JSON.stringify({ schemaVersion: 1, sha: 'b'.repeat(40), shortSha: 'bbbbbbbbbbbb' }, null, 2)}\n`,
        );
      }
      return okNpm();
    };
    const lines: string[] = [];
    const result = await runUpgrade(
      upgradeContext(pkgRoot, {
        sink: (line) => lines.push(line),
        fetch: redirectFetch(`${REPO_BASE}/releases/tag/v0.2.0`),
        runNpm,
      }),
    );
    assert.deepEqual(result, { exitCode: 0, changed: true, previousVersion: '0.1.0', targetVersion: '0.2.0' });
    assert.deepEqual(calls[1], [
      'i',
      '-g',
      '--prefix',
      prefix,
      '--no-audit',
      '--no-fund',
      '--prefer-online',
      `${REPO_BASE}/releases/download/v0.2.0/bm.tgz`,
    ]);
    const text = lines.join('\n');
    assert.match(text, /upgrade: upgrade complete 0\.1\.0 -> 0\.2\.0 \(bbbbbbbbbbbb\)/);
    assert.match(text, /repositories follow it through their links/);
  } finally {
    cleanup(root);
  }
});

test('runUpgrade --to skips /releases/latest and reports apply errors on npm failure or version mismatch', async () => {
  const root = tempDir('upgrade-errors');
  try {
    const { pkgRoot } = makeGlobalInstall(root, '0.2.0', 'bbbbbbbbbbbb');
    let fetched = false;
    const noFetch = fakeFetch(() => {
      fetched = true;
      return new Response(null, { status: 500 });
    });
    const toOld = { kind: 'tag', release: parseTargetVersion('0.1.0') } as const;

    await assertBmRejects(
      () =>
        runUpgrade(
          upgradeContext(pkgRoot, {
            target: toOld,
            fetch: noFetch,
            runNpm: (args) =>
              args[0] === '--version'
                ? okNpm()
                : { code: 1, stdout: '', stderr: 'npm error EACCES permission denied', command: 'npm i -g' },
          }),
        ),
      'apply',
      /EACCES/,
    );
    assert.equal(fetched, false);

    // npm exits 0, but disk version did not change to target -> apply error.
    await assertBmRejects(
      () => runUpgrade(upgradeContext(pkgRoot, { target: toOld, fetch: noFetch })),
      'apply',
      /expected installed version 0\.1\.0/,
    );
  } finally {
    cleanup(root);
  }
});

test('cli: parseArgs accepts upgrade options and rejects unrelated flags or bad versions', () => {
  const plain = parseArgs(['upgrade']);
  assert.equal(plain.verb, 'upgrade');
  assert.equal(plain.to, null);
  assert.equal(plain.dryRun, false);
  assert.equal(plain.force, false);

  const configured = parseArgs(['upgrade', '--to', 'v0.2.0', '--dry-run', '--force']);
  assert.equal(configured.verb, 'upgrade');
  assert.deepEqual(configured.to, { version: '0.2.0', tag: 'v0.2.0' });
  assert.equal(configured.dryRun, true);
  assert.equal(configured.force, true);

  assert.equal(parseArgs(['upgrade', '--help']).help, true);

  assertBmError(() => parseArgs(['upgrade', '--to']), 'usage', /--to needs a value/);
  assertBmError(() => parseArgs(['upgrade', '--to', 'not-a-version']), 'usage', /invalid version/);
  assertBmError(() => parseArgs(['upgrade', '--remote', 'https://example.com']), 'usage', /unknown option "--remote" for upgrade/);
  assertBmError(() => parseArgs(['upgrade', '--identity', 'recorded']), 'usage', /unknown option "--identity" for upgrade/);
  assertBmError(() => parseArgs(['init', '--to', '0.2.0']), 'usage', /unknown option "--to"/);
  assertBmError(() => parseArgs(['init', '--force']), 'usage', /unknown option "--force"/);
});

test('cli: bm --help lists upgrade and running upgrade from a git checkout exits 3', { skip: NEEDS_CHECKOUT }, () => {
  const home = tempDir('upgrade-cli-home');
  try {
    const help = runCli(['--help'], cliEnv(home));
    assert.equal(help.code, 0, help.stderr);
    assert.match(help.stdout, /bm upgrade \[--to <version>\] \[--dry-run\] \[--force\]/);

    const upgrade = runCli(['upgrade'], cliEnv(home));
    assert.equal(upgrade.code, EXIT_CODES.prerequisite, upgrade.stdout);
    assert.match(upgrade.stdout, /error \(prerequisite\): cannot self-upgrade from a git checkout/);
  } finally {
    cleanup(home);
  }
});
