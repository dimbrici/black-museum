// Where the framework payload comes from: a git checkout read at a ref, or an
// installed @dimbrici/bm package, which carries one commit named in a marker file
// instead of git history. Nothing here writes outside a scratch directory.

import * as fs from 'node:fs';
import * as path from 'node:path';
import { shortShaOf } from './source.ts';
import { BmError, copyTree, ensureDir, exists, readJsonIfExists, removeTree, run, runOrThrow } from './util.ts';

export const NODE_FLOOR = 22;

export type Sink = (line: string) => void;

export function checkNodeFloor(version: string, sink: Sink): void {
  const major = Number.parseInt(version.split('.')[0] ?? '', 10);
  if (Number.isNaN(major) || major < NODE_FLOOR) {
    throw new BmError(
      'prerequisite',
      `bm needs node >= ${NODE_FLOOR}; this runtime is node ${version} — upgrade node to ${NODE_FLOOR} or newer`,
    );
  }
  sink(`prerequisite node: ${version} >= ${NODE_FLOOR}`);
}

export function checkGitAvailable(): void {
  const probe = run('git', ['--version']);
  if (probe.code !== 0) {
    throw new BmError('prerequisite', 'git is required for repo mode and was not found on PATH');
  }
}

export function requireGit(frameworkRepo: string): void {
  if (installedFrameworkSha(frameworkRepo) === null) checkGitAvailable();
}

// An installed framework root (an installed @dimbrici/bm release tarball) carries this
// file instead of git history; `prepack` writes it with the commit the package was
// built from (tools/bm/write-marker.ts), and it is read back here rather than
// resolved through git.
export const INSTALLED_FRAMEWORK_MARKER = '.bm-framework.json';

export function readInstalledShortSha(pkgRoot: string): string | null {
  const marker = readJsonIfExists(path.join(pkgRoot, INSTALLED_FRAMEWORK_MARKER));
  const value = (marker as { shortSha?: unknown } | null)?.shortSha;
  return typeof value === 'string' && value.length > 0 ? value : null;
}

// The commit an installed (non-git) framework root was cut from, or null when
// the directory is a git checkout and must be resolved through git instead.
export function installedFrameworkSha(frameworkRepo: string): string | null {
  // An install root carries the marker; `--framework` points at its `framework/`
  // subdirectory, so the parent is checked too for older layouts.
  const candidates = [frameworkRepo, path.dirname(frameworkRepo)];
  const markerAbs = candidates
    .map((dir) => path.join(dir, INSTALLED_FRAMEWORK_MARKER))
    .find((abs) => exists(abs));
  if (markerAbs === undefined) return null;
  let parsed: unknown;
  try {
    parsed = JSON.parse(fs.readFileSync(markerAbs, 'utf8'));
  } catch (error) {
    throw new BmError(
      'prerequisite',
      `framework root ${frameworkRepo} has an unreadable ${INSTALLED_FRAMEWORK_MARKER}: ${(error as Error).message}`,
    );
  }
  const sha = (parsed as { sha?: unknown } | null)?.sha;
  if (typeof sha !== 'string' || !/^[0-9a-f]{40}$/.test(sha)) {
    throw new BmError(
      'prerequisite',
      `framework root ${frameworkRepo} has an invalid ${INSTALLED_FRAMEWORK_MARKER}: expected {"sha":"<40 hex>"}`,
    );
  }
  return sha;
}

// A commit this checkout must hold. Read back rather than trusted: a record naming
// a commit the checkout no longer has is a prerequisite failure, not drift.
export function resolveInRepo(frameworkRepo: string, rev: string, what: string): string {
  if (!exists(frameworkRepo) || !fs.statSync(frameworkRepo).isDirectory()) {
    throw new BmError('prerequisite', `framework checkout ${frameworkRepo} is not a directory`);
  }
  // An installed release root is not a git checkout. It carries exactly one
  // commit, named in its marker, and every ref resolves to that commit.
  const installed = installedFrameworkSha(frameworkRepo);
  if (installed !== null) {
    const wanted = rev.replace(/\^\{commit\}$/, '');
    if (wanted === installed || wanted === shortShaOf(installed)) return installed;
    // An installed root holds exactly one commit, so a symbolic ref (`main`,
    // `HEAD`) names that commit too. Only a *different* concrete sha is a miss.
    const looksLikeSha = /^[0-9a-f]{7,40}$/i.test(wanted);
    if (!looksLikeSha) return installed;
    throw new BmError(
      'prerequisite',
      `framework root ${frameworkRepo} is an installed copy of ${shortShaOf(installed)} and does not resolve ${what}`,
    );
  }
  const resolve = run('git', ['-C', frameworkRepo, 'rev-parse', '--verify', `${rev}^{commit}`]);
  if (resolve.code !== 0) {
    throw new BmError(
      'prerequisite',
      `framework checkout ${frameworkRepo} does not resolve ${what}: ${(resolve.stderr || resolve.stdout).trim()}`,
    );
  }
  return resolve.stdout.trim();
}

// Extracts the tree at `sha` into `tree`: copied from an installed package (minus
// its marker), or exported from git. Read-only for the framework root.
export function extractTree(frameworkRepo: string, sha: string, tree: string, scratch: string): void {
  ensureDir(tree);
  if (installedFrameworkSha(frameworkRepo) !== null) {
    copyTree(frameworkRepo, tree);
    removeTree(path.join(tree, INSTALLED_FRAMEWORK_MARKER));
    return;
  }
  const archive = path.join(scratch, 'payload.tar');
  runOrThrow('prerequisite', 'framework archive', 'git', ['-C', frameworkRepo, 'archive', '--format=tar', `--output=${archive}`, sha]);
  runOrThrow('prerequisite', 'framework extract', 'tar', ['-xf', archive, '-C', tree]);
  removeTree(archive);
}
