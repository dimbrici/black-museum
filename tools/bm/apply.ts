// P3 apply half: stage inside each destination parent, swap atomically per owned
// root, re-inspect, and roll back on any failure. Nothing is written before the
// caller has a complete fetched payload, and no failure leaves a half-replaced root.

import * as fs from 'node:fs';
import * as path from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import {
  expectedFromPayload,
  inspectHome,
  readInstallRecord,
  type CheckIdentity,
  type Expected,
} from './inspect.ts';
import {
  assertWritable,
  installRecordPath,
  loadOwnedTable,
  protectedRoots,
  TABLE_VERSION,
  tableSelfCheck,
} from './map.ts';
import type { Plan, ReplaceRootAction, WriteFileAction, WriteSeedAction } from './plan.ts';
import type { Payload } from './source.ts';
import {
  BmError,
  copyTree,
  diffSnapshots,
  ensureDir,
  exists,
  isExecutable,
  isSymlink,
  removeTree,
  sha256OfFile,
  snapshotTree,
  type SnapshotEntry,
  writeFileAtomic,
} from './util.ts';

export type RootApplyResult = {
  id: string;
  destAbs: string;
  status: 'replaced' | 'restored' | 'created';
  added: string[];
  changed: string[];
  modeChanged: string[];
  removed: string[];
  oldPath: string | null;
};

export type FileApplyResult = { id: string; destAbs: string; status: 'written' | 'unchanged' };
export type SeedApplyResult = { id: string; destAbs: string; status: 'written' | 'kept' };

export type ApplyResult = {
  ok: boolean;
  changed: boolean;
  roots: RootApplyResult[];
  files: FileApplyResult[];
  seeds: SeedApplyResult[];
  deferred: string[];
  notes: string[];
  recordPath: string | null;
};

export type ApplyContext = {
  home: string;
  project: string;
  identity: CheckIdentity;
};

export type ApplyOptions = {
  // Test-only fault injection point: abort right after the named root is swapped.
  faultAfterRoot?: string;
  now?: () => Date;
  // Gate 3 is open (per-run archive versus Git): this tool writes no archive. A
  // `.old/` copy exists only for in-run recovery and is removed on success unless
  // this flag keeps it.
  keepOldCopies?: boolean;
};

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function stageDirFor(destAbs: string, rootId: string): string {
  const suffix = `${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  return path.join(path.dirname(destAbs), `.bm-stage-${rootId}-${suffix}`);
}

function putFile(fromAbs: string, toAbs: string, mode: number): void {
  ensureDir(path.dirname(toAbs));
  fs.copyFileSync(fromAbs, toAbs);
  fs.chmodSync(toAbs, mode);
}

// Seeds that live inside a root are carried through the swap, so the swap stays a
// single rename and a space-owned seed already on disk is never missing from the
// live tree. A seed that is absent before the run is left out of the stage and
// written afterwards by its own `write-seed` action, which reports it as written.
function carrySeeds(rootAbs: string, expected: Expected, stageAbs: string): string[] {
  const carried: string[] = [];
  for (const seed of expected.seeds) {
    const rel = path.relative(rootAbs, seed.destAbs);
    if (rel === '' || rel.startsWith('..') || path.isAbsolute(rel)) continue;
    const relPosix = rel.split(path.sep).join('/');
    if (exists(seed.destAbs) && !isSymlink(seed.destAbs)) {
      putFile(seed.destAbs, path.join(stageAbs, relPosix), 0o644);
      carried.push(`${relPosix} (kept)`);
    }
  }
  return carried;
}

function replaceRoot(
  action: ReplaceRootAction,
  expected: Expected,
  payload: Payload,
  notes: string[],
): RootApplyResult {
  const destAbs = action.destAbs;
  const rootId = action.rootId;
  if (isSymlink(destAbs)) throw new BmError('guard', `refusing to replace symlinked root ${destAbs}`);
  const rootExpected = expected.roots.find((root) => root.id === rootId);
  if (!rootExpected || rootExpected.files.length === 0) {
    throw new BmError('apply', `refusing to replace ${destAbs} with an empty payload for root ${rootId}`);
  }

  const oldPath = `${destAbs}.old`;
  const stageAbs = stageDirFor(destAbs, rootId);
  const existed = exists(destAbs);

  try {
    // Repair a root left absent by a crash between the two renames of a previous
    // run: the previous state is in `.old`, so put it back before replacing.
    if (!existed && exists(oldPath)) {
      fs.renameSync(oldPath, destAbs);
      notes.push(`recovered ${destAbs} from ${oldPath} left by an interrupted run`);
    }

    ensureDir(stageAbs);
    for (const file of rootExpected.files) {
      const staged = payload.files.find((entry) => entry.sourcePath === file.sourcePath);
      if (!staged) {
        throw new BmError('internal', `staged payload lost ${file.sourcePath} while building ${rootId}`);
      }
      putFile(staged.stagingAbs, path.join(stageAbs, file.rel), file.exec ? 0o755 : 0o644);
    }
    for (const carried of carrySeeds(destAbs, expected, stageAbs)) {
      notes.push(`seed carried through swap: ${rootId}/${carried}`);
    }

    ensureDir(path.dirname(destAbs));
    removeTree(oldPath);
    if (exists(destAbs)) fs.renameSync(destAbs, oldPath);
    try {
      fs.renameSync(stageAbs, destAbs);
    } catch (error) {
      if (exists(oldPath) && !exists(destAbs)) fs.renameSync(oldPath, destAbs);
      throw new BmError('apply', `swap of ${destAbs} failed: ${errorText(error)}`);
    }
    return {
      id: rootId,
      destAbs,
      status: existed ? 'replaced' : 'created',
      added: action.added,
      changed: action.changed,
      modeChanged: action.modeChanged,
      removed: action.removed,
      oldPath: existed ? oldPath : null,
    };
  } finally {
    removeTree(stageAbs);
  }
}

function writeOwnedFile(action: WriteFileAction, payload: Payload): FileApplyResult {
  const staged = payload.files.find((file) => file.sourcePath === action.sourcePath);
  if (!staged) {
    throw new BmError('internal', `staged payload has no source ${action.sourcePath} for ${action.destAbs}`);
  }
  const tableMode = loadOwnedTable().files.find((file) => file.id === action.id)?.mode ?? 0o755;
  const present = exists(action.destAbs) && !isSymlink(action.destAbs);
  // The table owns the mode as well as the bytes: a matching file whose exec bit
  // was lost is repaired, because `check` reports that state as drift.
  if (
    present &&
    sha256OfFile(action.destAbs) === staged.sha256 &&
    isExecutable(fs.statSync(action.destAbs).mode) === isExecutable(tableMode)
  ) {
    return { id: action.id, destAbs: action.destAbs, status: 'unchanged' };
  }
  writeFileAtomic(action.destAbs, fs.readFileSync(staged.stagingAbs), tableMode);
  return { id: action.id, destAbs: action.destAbs, status: 'written' };
}

function writeSeed(action: WriteSeedAction, payload: Payload): SeedApplyResult {
  // Seed-only: an existing file is never overwritten, whatever its content.
  if (exists(action.destAbs)) return { id: action.id, destAbs: action.destAbs, status: 'kept' };
  const staged = payload.files.find((file) => file.sourcePath === action.sourcePath);
  if (!staged) throw new BmError('internal', `staged payload has no source ${action.sourcePath} for seed ${action.id}`);
  writeFileAtomic(action.destAbs, fs.readFileSync(staged.stagingAbs), 0o644);
  return { id: action.id, destAbs: action.destAbs, status: 'written' };
}

// The record says what is installed: the sha, and each file with its hash, so that a
// later version can tell its own old files from anyone else's. A record that already
// says so is left alone, which keeps `installedAt` meaningful and a repeated install a
// true no-op. `expected` is the payload that was actually installed. A deferred root
// was not written, so its earlier list stays.
export function writeInstallRecord(
  home: string,
  project: string,
  expected: Expected,
  options: { now?: () => Date; deferred?: string[] } = {},
): string | null {
  const existing = readInstallRecord(home);
  const { resolved } = expected;
  const files = { ...existing.files };
  for (const root of expected.roots) {
    if (options.deferred?.includes(root.destAbs)) continue;
    files[root.id] = Object.fromEntries(root.files.map((file) => [file.rel, file.sha256]));
  }
  if (existing.sha === resolved.sha && isDeepStrictEqual(existing.files, files)) return null;
  const recordAbs = installRecordPath(home);
  assertWritable(recordAbs, protectedRoots(home, project));
  const now = options.now ? options.now() : new Date();
  const record = {
    tableVersion: TABLE_VERSION,
    sha: resolved.sha,
    shortSha: resolved.shortSha,
    installedAt: now.toISOString(),
    files,
  };
  writeFileAtomic(recordAbs, `${JSON.stringify(record, null, 2)}\n`, 0o644);
  return recordAbs;
}

// Re-inspect only what this run claimed to write: a deferred root is not this
// run's responsibility, and a seed kept in place is not a failure.
function verifyAfter(plan: Plan, expected: Expected, result: ApplyResult): string[] {
  const replaced = new Set(result.roots.map((root) => root.id));
  const written = new Set(result.files.filter((file) => file.status === 'written').map((file) => file.id));
  const report = inspectHome(expected, { stale: null });
  const problems: string[] = [];
  for (const root of report.roots) {
    if (!replaced.has(root.id)) continue;
    if (root.status !== 'match') problems.push(`root ${root.id} is ${root.status} at ${root.destAbs}`);
  }
  for (const file of report.ownedFiles) {
    if (!written.has(file.id)) continue;
    if (file.status !== 'match') problems.push(`file ${file.id} is ${file.status} at ${file.destAbs}`);
  }
  for (const seed of report.seeds) {
    if (!seed.present) problems.push(`seed ${seed.id} missing at ${seed.destAbs}`);
  }
  const unplanned = plan.actions.filter(
    (action) => action.kind === 'replace-root' && !replaced.has(action.rootId),
  );
  for (const action of unplanned) {
    if (action.kind === 'replace-root') problems.push(`planned root ${action.rootId} was not replaced`);
  }
  return problems;
}

type Restorable = { destAbs: string; oldPath: string | null; before: Map<string, SnapshotEntry> };

// Restore every swapped root to its pre-run snapshot. `.old/` is copied back, not
// renamed away, so the previous state stays on disk for the human after a failure.
function rollback(swapped: Restorable[], result: ApplyResult): string[] {
  const failures: string[] = [];
  for (const entry of [...swapped].reverse()) {
    const rootResult = result.roots.find((root) => root.destAbs === entry.destAbs);
    try {
      if (entry.oldPath === null || !exists(entry.oldPath)) {
        removeTree(entry.destAbs);
      } else {
        removeTree(entry.destAbs);
        copyTree(entry.oldPath, entry.destAbs);
      }
      const restored = snapshotTree(entry.destAbs);
      const drift = diffSnapshots(entry.before, restored);
      if (drift.length > 0) {
        failures.push(`restored ${entry.destAbs} differs from its pre-run state: ${drift.join(', ')}`);
        continue;
      }
      if (rootResult) rootResult.status = 'restored';
    } catch (error) {
      failures.push(`could not restore ${entry.destAbs}: ${errorText(error)}`);
    }
  }
  return failures;
}

function sweepStageResidue(destAbsList: string[]): void {
  for (const destAbs of destAbsList) {
    const parent = path.dirname(destAbs);
    let names: string[] = [];
    try {
      names = fs.readdirSync(parent);
    } catch {
      continue;
    }
    for (const name of names) {
      if (name.startsWith('.bm-stage-')) removeTree(path.join(parent, name));
    }
  }
}

export function apply(
  plan: Plan,
  payload: Payload,
  context: ApplyContext,
  options: ApplyOptions = {},
): ApplyResult {
  if (plan.kind === 'blocked') throw new BmError('apply', 'refusing to apply a blocked plan');

  const expected = expectedFromPayload(payload, context);
  const guardRoots = protectedRoots(context.home, context.project);

  // Preflight before the first write: table invariants, then the protected-path
  // guard on every path this run will touch.
  const tableProblems = tableSelfCheck(context.home, context.project);
  if (tableProblems.length > 0) {
    throw new BmError('guard', `owned-path table failed its self-check: ${tableProblems.join('; ')}`);
  }
  const recordAbs = installRecordPath(context.home);
  assertWritable(recordAbs, guardRoots);
  for (const action of plan.actions) {
    if (action.kind === 'defer-gated') continue;
    assertWritable(action.destAbs, guardRoots);
  }

  const result: ApplyResult = {
    ok: false,
    changed: false,
    roots: [],
    files: [],
    seeds: [],
    deferred: [],
    notes: [],
    recordPath: null,
  };

  // Pre-run snapshots of every root this plan will replace, taken before any write.
  const rootDestList = plan.actions
    .filter((action): action is ReplaceRootAction => action.kind === 'replace-root')
    .map((action) => action.destAbs);
  const before = new Map<string, Map<string, SnapshotEntry>>(
    rootDestList.map((destAbs) => [destAbs, snapshotTree(destAbs)]),
  );

  const swapped: Restorable[] = [];
  try {
    for (const action of plan.actions) {
      if (action.kind === 'defer-gated') {
        result.deferred.push(action.destAbs);
        result.notes.push(`deferred ${action.rootId}: ${action.gate}`);
        continue;
      }
      if (action.kind === 'replace-root') {
        const rootResult = replaceRoot(action, expected, payload, result.notes);
        result.roots.push(rootResult);
        swapped.push({
          destAbs: action.destAbs,
          oldPath: rootResult.oldPath,
          before: before.get(action.destAbs) ?? new Map(),
        });
        if (options.faultAfterRoot === action.rootId) {
          throw new BmError('apply', `fault injection: aborting after root ${action.rootId} was swapped`);
        }
        continue;
      }
      if (action.kind === 'write-file') {
        result.files.push(writeOwnedFile(action, payload));
        continue;
      }
      result.seeds.push(writeSeed(action, payload));
    }

    const problems = verifyAfter(plan, expected, result);
    if (problems.length > 0) {
      throw new BmError('apply', `post-swap re-inspection failed: ${problems.join('; ')}`);
    }

    result.changed =
      result.roots.length > 0 ||
      result.files.some((file) => file.status === 'written') ||
      result.seeds.some((seed) => seed.status === 'written');

    // A record that already matches is not rewritten: `changed` describes the tree.
    result.recordPath = writeInstallRecord(context.home, context.project, expected, {
      now: options.now,
      deferred: result.deferred,
    });

    if (options.keepOldCopies !== true) {
      for (const entry of swapped) {
        if (entry.oldPath !== null) removeTree(entry.oldPath);
      }
    }

    result.ok = true;
    return result;
  } catch (error) {
    const rollbackFailures = rollback(swapped, result);
    sweepStageResidue(rootDestList);
    const tail =
      rollbackFailures.length > 0
        ? `; rollback incomplete: ${rollbackFailures.join('; ')}`
        : '; every swapped root matches its pre-run state and the .old copies are kept';
    throw new BmError('apply', `${errorText(error)}${tail}`);
  }
}
