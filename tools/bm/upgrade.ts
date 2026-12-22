// Self-upgrade for the installed `@dimbrici/bm` CLI.
//
// Resolves the target release tag from the GitHub Releases redirect (or an
// explicit `--to <version>`), verifies that `bm` is running from a global npm
// installation, and delegates the in-place upgrade to `npm i -g --prefix <prefix>`.

import * as fs from 'node:fs';
import * as path from 'node:path';
import { checkNodeFloor, readInstalledShortSha, type Sink } from './repo.ts';
import { readJsonIfExists, run, BmError, type RunOptions, type RunResult } from './util.ts';

export const STABLE_ASSET_NAME = 'bm.tgz';

export type ReleaseVersion = {
  version: string;
  tag: string;
};

type ParsedSemver = ReleaseVersion & {
  core: [number, number, number];
  prerelease: string[];
};

const SEMVER_PATTERN = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$/;
const NUMERIC_ID = /^\d+$/;
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]']);

function tryParseSemver(raw: string): ParsedSemver | null {
  const match = SEMVER_PATTERN.exec(raw.trim());
  if (match === null) return null;
  const version = `${match[1]}.${match[2]}.${match[3]}${match[4] === undefined ? '' : `-${match[4]}`}`;
  return {
    version,
    tag: `v${version}`,
    core: [Number(match[1]), Number(match[2]), Number(match[3])],
    prerelease: match[4] === undefined ? [] : match[4].split('.'),
  };
}

export function parseTargetVersion(raw: string): ReleaseVersion {
  const parsed = tryParseSemver(raw);
  if (parsed === null) {
    throw new BmError(
      'usage',
      `invalid version ${JSON.stringify(raw)}; expected a release version like 0.2.0 or v0.2.0`,
    );
  }
  return { version: parsed.version, tag: parsed.tag };
}

function extractRepositoryUrl(repository: unknown): string {
  if (typeof repository === 'string') return repository.trim();
  if (typeof repository === 'object' && repository !== null && 'url' in repository) {
    const url = (repository as { url?: unknown }).url;
    if (typeof url === 'string') return url.trim();
  }
  return '';
}

export function parseReleaseBaseUrl(repository: unknown): string {
  const raw = extractRepositoryUrl(repository);
  if (raw === '') {
    throw new BmError('prerequisite', 'package.json has no repository URL to resolve releases from');
  }
  const cleaned = raw.replace(/^git\+/, '').replace(/\.git$/, '').replace(/\/+$/, '');
  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    throw new BmError('prerequisite', `invalid repository URL in package.json: ${raw}`);
  }
  const isHttps = parsed.protocol === 'https:';
  const isLoopbackHttp = parsed.protocol === 'http:' && LOOPBACK_HOSTS.has(parsed.hostname);
  if (!isHttps && !isLoopbackHttp) {
    throw new BmError(
      'prerequisite',
      `release base URL must use https (got ${parsed.protocol} from ${raw})`,
    );
  }
  return `${parsed.origin}${parsed.pathname.replace(/\/+$/, '')}`;
}

function compareOrdered<T extends number | string>(a: T, b: T): -1 | 0 | 1 {
  if (a < b) return -1;
  if (a > b) return 1;
  return 0;
}

function comparePrereleaseId(a: string, b: string): -1 | 0 | 1 {
  const aNum = NUMERIC_ID.test(a);
  const bNum = NUMERIC_ID.test(b);
  if (aNum && bNum) return compareOrdered(Number(a), Number(b));
  if (aNum) return -1;
  if (bNum) return 1;
  return compareOrdered(a, b);
}

function comparePrerelease(a: string[], b: string[]): -1 | 0 | 1 {
  if (a.length === 0 && b.length === 0) return 0;
  if (a.length === 0) return 1;
  if (b.length === 0) return -1;
  const len = Math.min(a.length, b.length);
  for (let i = 0; i < len; i += 1) {
    const diff = comparePrereleaseId(a[i], b[i]);
    if (diff !== 0) return diff;
  }
  return compareOrdered(a.length, b.length);
}

export function compareSemver(a: string, b: string): -1 | 0 | 1 {
  const left = tryParseSemver(a);
  const right = tryParseSemver(b);
  if (left === null || right === null) {
    throw new BmError('internal', `cannot parse SemVer version ${JSON.stringify(left === null ? a : b)}`);
  }
  for (const index of [0, 1, 2] as const) {
    const diff = compareOrdered(left.core[index], right.core[index]);
    if (diff !== 0) return diff;
  }
  return comparePrerelease(left.prerelease, right.prerelease);
}

export type InstallLayout =
  | { kind: 'global'; prefix: string; packageRoot: string }
  | { kind: 'checkout'; packageRoot: string }
  | { kind: 'npx'; packageRoot: string }
  | { kind: 'local'; packageRoot: string };

function stripTrailingSegments(dir: string, suffix: string[]): string | null {
  let cursor = dir;
  for (let i = suffix.length - 1; i >= 0; i -= 1) {
    if (path.basename(cursor) !== suffix[i]) return null;
    const parent = path.dirname(cursor);
    if (parent === cursor) return null;
    cursor = parent;
  }
  return cursor;
}

export function detectInstallLayout(
  pkgRoot: string,
  packageName: string,
  platform: NodeJS.Platform = process.platform,
): InstallLayout {
  const resolved = path.resolve(pkgRoot);
  if (fs.existsSync(path.join(resolved, '.git'))) {
    return { kind: 'checkout', packageRoot: resolved };
  }
  if (resolved.split(path.sep).includes('_npx')) {
    return { kind: 'npx', packageRoot: resolved };
  }
  const nameSegments = packageName.split('/');
  const posixPrefix = stripTrailingSegments(resolved, ['lib', 'node_modules', ...nameSegments]);
  if (posixPrefix !== null) {
    return { kind: 'global', prefix: posixPrefix, packageRoot: resolved };
  }
  if (platform === 'win32') {
    const winPrefix = stripTrailingSegments(resolved, ['node_modules', ...nameSegments]);
    if (winPrefix !== null && !fs.existsSync(path.join(winPrefix, 'package.json'))) {
      return { kind: 'global', prefix: winPrefix, packageRoot: resolved };
    }
  }
  return { kind: 'local', packageRoot: resolved };
}

export type FetchLike = (url: string, init?: RequestInit) => Promise<Response>;

const REDIRECT_STATUSES = new Set([301, 302, 303, 307, 308]);
const RELEASE_TAG_PATH = /\/releases\/tag\/(v[^/]+)$/;
const RESOLVE_TIMEOUT_MS = 15_000;

export function tarballUrlFor(releaseBaseUrl: string, tag: string): string {
  return `${releaseBaseUrl}/releases/download/${tag}/${STABLE_ASSET_NAME}`;
}

function parseRedirectLocation(latestUrl: string, location: string | null): ReleaseVersion {
  if (location === null || location.trim() === '') {
    throw new BmError('fetch', `redirect from ${latestUrl} carried no Location header`);
  }
  let target: URL;
  try {
    target = new URL(location, latestUrl);
  } catch {
    throw new BmError('fetch', `invalid redirect Location from ${latestUrl}: ${location}`);
  }
  if (target.origin !== new URL(latestUrl).origin) {
    throw new BmError('fetch', `unexpected cross-origin redirect from ${latestUrl}: ${target.toString()}`);
  }
  const match = RELEASE_TAG_PATH.exec(target.pathname);
  if (match !== null) {
    const parsed = tryParseSemver(match[1]);
    if (parsed !== null) return { version: parsed.version, tag: parsed.tag };
  }
  if (/\/releases\/?$/.test(target.pathname)) {
    throw new BmError('fetch', `no releases published yet at ${latestUrl}`);
  }
  throw new BmError('fetch', `unexpected redirect target from ${latestUrl}: ${target.toString()}`);
}

export async function resolveLatestRelease(
  releaseBaseUrl: string,
  fetchImpl: FetchLike = globalThis.fetch,
): Promise<ReleaseVersion> {
  const latestUrl = `${releaseBaseUrl}/releases/latest`;
  let response: Response;
  try {
    response = await fetchImpl(latestUrl, {
      method: 'HEAD',
      redirect: 'manual',
      signal: AbortSignal.timeout(RESOLVE_TIMEOUT_MS),
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    throw new BmError('fetch', `cannot reach ${latestUrl}: ${detail}`);
  }
  if (response.status === 404) {
    throw new BmError('fetch', `no releases found at ${latestUrl}`);
  }
  if (!REDIRECT_STATUSES.has(response.status)) {
    throw new BmError(
      'fetch',
      `expected redirect from ${latestUrl}, got HTTP ${response.status}`,
    );
  }
  return parseRedirectLocation(latestUrl, response.headers.get('location'));
}

export type UpgradePlanInput = {
  currentVersion: string;
  targetVersion: string;
  explicitTarget: boolean;
  force: boolean;
};

export type UpgradePlan =
  | { kind: 'up-to-date'; reason: 'same' | 'ahead' }
  | { kind: 'install'; direction: 'upgrade' | 'downgrade' | 'reinstall' };

export function planUpgrade(input: UpgradePlanInput): UpgradePlan {
  const cmp = compareSemver(input.currentVersion, input.targetVersion);
  switch (cmp) {
    case 0:
      return input.force
        ? { kind: 'install', direction: 'reinstall' }
        : { kind: 'up-to-date', reason: 'same' };
    case 1:
      return input.explicitTarget || input.force
        ? { kind: 'install', direction: 'downgrade' }
        : { kind: 'up-to-date', reason: 'ahead' };
    case -1:
      return { kind: 'install', direction: 'upgrade' };
  }
}

export type UpgradeTarget =
  | { kind: 'latest' }
  | { kind: 'tag'; release: ReleaseVersion };

export type RunNpm = (args: string[], options?: RunOptions) => RunResult;

export type UpgradeContext = {
  packageRoot: string;
  packageName: string;
  target: UpgradeTarget;
  dryRun: boolean;
  force: boolean;
  sink: Sink;
  fetch?: FetchLike;
  runNpm?: RunNpm;
  nodeVersion?: string;
  platform?: NodeJS.Platform;
};

export type UpgradeRun = {
  exitCode: number;
  changed: boolean;
  previousVersion: string;
  targetVersion: string;
};

type PackageManifest = {
  version?: unknown;
  repository?: unknown;
};

type InstalledMetadata = {
  version: string;
  shortSha: string | null;
  releaseBaseUrl: string;
};

function defaultRunNpm(args: string[], options?: RunOptions): RunResult {
  return run('npm', args, options);
}

function readPackageManifest(pkgRoot: string): PackageManifest {
  const manifest = readJsonIfExists(path.join(pkgRoot, 'package.json'));
  if (typeof manifest !== 'object' || manifest === null) {
    throw new BmError('internal', `cannot read package.json at ${pkgRoot}`);
  }
  return manifest as PackageManifest;
}

function readPackageVersion(manifest: PackageManifest, pkgRoot: string): string {
  const parsed = typeof manifest.version === 'string' ? tryParseSemver(manifest.version) : null;
  if (parsed === null) {
    throw new BmError('internal', `package.json at ${pkgRoot} has no valid version string`);
  }
  return parsed.version;
}

function readInstalledMetadata(pkgRoot: string): InstalledMetadata {
  const manifest = readPackageManifest(pkgRoot);
  return {
    version: readPackageVersion(manifest, pkgRoot),
    shortSha: readInstalledShortSha(pkgRoot),
    releaseBaseUrl: parseReleaseBaseUrl(manifest.repository),
  };
}

function installHint(pkgRoot: string): string {
  try {
    const base = parseReleaseBaseUrl(readPackageManifest(pkgRoot).repository);
    return `npm i -g ${base}/releases/latest/download/${STABLE_ASSET_NAME}`;
  } catch {
    return 'npm i -g <release tarball URL>';
  }
}

function assertGlobalLayout(layout: InstallLayout): string {
  switch (layout.kind) {
    case 'global':
      return layout.prefix;
    case 'checkout':
      throw new BmError(
        'prerequisite',
        `cannot self-upgrade from a git checkout (${layout.packageRoot}); update with git pull, or install globally with: ${installHint(layout.packageRoot)}`,
      );
    case 'npx':
      throw new BmError(
        'prerequisite',
        `cannot self-upgrade an ephemeral npx run; install globally first with: ${installHint(layout.packageRoot)}`,
      );
    case 'local':
      throw new BmError(
        'prerequisite',
        `cannot self-upgrade a non-global installation at ${layout.packageRoot}; install globally with: ${installHint(layout.packageRoot)}`,
      );
    default: {
      const _exhaustive: never = layout;
      throw new BmError('internal', `unexpected layout: ${String(_exhaustive)}`);
    }
  }
}

function checkNpmAvailable(runNpm: RunNpm): void {
  try {
    const probe = runNpm(['--version']);
    if (probe.code === 0) return;
  } catch {
    // Handled below as a missing prerequisite.
  }
  throw new BmError('prerequisite', 'npm is required for upgrade and was not found on PATH');
}

function formatVersion(version: string, shortSha: string | null): string {
  return shortSha === null ? version : `${version} (${shortSha})`;
}

function applyNpmUpgrade(runNpm: RunNpm, prefix: string, tarballUrl: string): void {
  const args = [
    'i',
    '-g',
    '--prefix',
    prefix,
    '--no-audit',
    '--no-fund',
    '--prefer-online',
    tarballUrl,
  ];
  const result = runNpm(args, { env: { npm_config_update_notifier: 'false' } });
  if (result.code !== 0) {
    const detail = (result.stderr || result.stdout).trim().split('\n').slice(-3).join(' | ');
    throw new BmError('apply', `npm upgrade failed: ${detail || `exit ${result.code}`}`);
  }
}

function verifyInstalled(pkgRoot: string, expectedVersion: string): { version: string; shortSha: string | null } {
  const version = readPackageVersion(readPackageManifest(pkgRoot), pkgRoot);
  if (version !== expectedVersion) {
    throw new BmError(
      'apply',
      `expected installed version ${expectedVersion} after npm install, found ${version}`,
    );
  }
  return { version, shortSha: readInstalledShortSha(pkgRoot) };
}

export async function runUpgrade(context: UpgradeContext): Promise<UpgradeRun> {
  const { nodeVersion = process.versions.node, runNpm = defaultRunNpm } = context;
  checkNodeFloor(nodeVersion, context.sink);
  const layout = detectInstallLayout(context.packageRoot, context.packageName, context.platform);
  const prefix = assertGlobalLayout(layout);
  const current = readInstalledMetadata(layout.packageRoot);
  checkNpmAvailable(runNpm);

  const target =
    context.target.kind === 'tag'
      ? context.target.release
      : await resolveLatestRelease(current.releaseBaseUrl, context.fetch);
  const plan = planUpgrade({
    currentVersion: current.version,
    targetVersion: target.version,
    explicitTarget: context.target.kind === 'tag',
    force: context.force,
  });

  context.sink(`bm upgrade${context.dryRun ? ' --dry-run' : ''}`);
  context.sink(`current: ${formatVersion(current.version, current.shortSha)}`);
  context.sink(`target:  ${target.version} (${target.tag})`);

  if (plan.kind === 'up-to-date') {
    const detail =
      plan.reason === 'same'
        ? `upgrade: already up to date (${current.version})`
        : `upgrade: already ahead of latest release (current ${current.version}, latest ${target.version}); pass --to ${target.tag} or --force to reinstall`;
    context.sink(detail);
    return { exitCode: 0, changed: false, previousVersion: current.version, targetVersion: target.version };
  }

  const tarballUrl = tarballUrlFor(current.releaseBaseUrl, target.tag);
  context.sink(`source:  ${tarballUrl}`);
  context.sink(`prefix:  ${prefix}`);
  if (context.dryRun) {
    context.sink(
      `dry-run: would ${plan.direction} ${current.version} -> ${target.version} (no changes written)`,
    );
    return { exitCode: 0, changed: false, previousVersion: current.version, targetVersion: target.version };
  }

  applyNpmUpgrade(runNpm, prefix, tarballUrl);
  const verified = verifyInstalled(layout.packageRoot, target.version);
  context.sink(
    `upgrade: ${plan.direction} complete ${current.version} -> ${formatVersion(verified.version, verified.shortSha)}`,
  );
  context.sink("note: the new version set the machine up when it installed; repositories follow it through their links, and `bm check` shows anything left to do");
  return { exitCode: 0, changed: true, previousVersion: current.version, targetVersion: verified.version };
}
