// P2 plan half: turn an inspection into a decision. `planApply` decides
// no-op / replace / blocked and names every action; `formatCheck` turns the same
// inspection into the text and exit code of `bm check`.

import { findProtectedViolation, protectedRoots } from './map.ts';
import type { Report, RootCheck } from './inspect.ts';
import { EXIT_CODES } from './util.ts';

export type ReplaceRootAction = {
  kind: 'replace-root';
  rootId: string;
  destAbs: string;
  added: string[];
  changed: string[];
  modeChanged: string[];
  removed: string[];
};

export type WriteFileAction = {
  kind: 'write-file';
  id: string;
  destAbs: string;
  sourcePath: string;
  reason: 'missing' | 'corrupt' | 'mode';
};

export type WriteSeedAction = {
  kind: 'write-seed';
  id: string;
  destAbs: string;
  sourcePath: string;
};

export type DeferGatedAction = {
  kind: 'defer-gated';
  rootId: string;
  destAbs: string;
  gate: string;
};

export type PlanAction = ReplaceRootAction | WriteFileAction | WriteSeedAction | DeferGatedAction;

export type BlockedReason = {
  kind: 'prerequisite' | 'foreign' | 'duplicate' | 'guard';
  detail: string;
  exitCode: number;
};

export type Plan = {
  kind: 'no-op' | 'replace' | 'blocked';
  actions: PlanAction[];
  blocked: BlockedReason[];
  notes: string[];
  exitCode: number;
};

export type PlanOptions = {
  // Writing a gated root needs explicit authority from the caller (Gate 1,
  // QP-009 / T248). Without it the root is deferred, never silently written.
  allowGatedExtensions?: boolean;
};

export function listLimit(names: string[], limit = 10): string {
  if (names.length <= limit) return names.join(', ');
  return `${names.slice(0, limit).join(', ')} (+${names.length - limit} more)`;
}

// Every owned root holding a path the payload does not explain. Folder replacement
// would delete those paths, so any of them is a stop condition, not just the
// extensions root the first implementation checked.
export function foreignRoots(report: Report): RootCheck[] {
  return report.roots.filter((root) => root.foreign.length > 0 || root.foreignDirs.length > 0);
}

function foreignEntries(root: RootCheck): string[] {
  return [...root.foreign, ...root.foreignDirs];
}

export function planApply(report: Report, options: PlanOptions = {}): Plan {
  const blocked: BlockedReason[] = [];
  const notes: string[] = [];

  for (const missing of report.prerequisites.missing) {
    blocked.push({
      kind: 'prerequisite',
      detail: `missing prerequisite: ${missing}`,
      exitCode: EXIT_CODES.prerequisite,
    });
  }

  // Unconditional stop conditions. A foreign file or a duplicated extension is a
  // question for the human, not something this tool resolves by writing or deleting.
  for (const root of foreignRoots(report)) {
    blocked.push({
      kind: 'foreign',
      detail: `foreign path in ${root.destAbs}: ${listLimit(foreignEntries(root))} (stop condition: nothing is deleted; if an earlier bm version put it there, delete it and run bm update again)`,
      exitCode: EXIT_CODES.foreign,
    });
  }

  if (report.duplicates.length > 0) {
    blocked.push({
      kind: 'duplicate',
      detail: `extension present in both the global and project roots: ${listLimit(
        report.duplicates.map((duplicate) => `${duplicate.name} (${duplicate.globalPath} / ${duplicate.projectPath})`),
      )}`,
      exitCode: EXIT_CODES.duplicate,
    });
  }

  const guardRoots = protectedRoots(report.home, report.project);
  const guardCheck = (label: string, destAbs: string): void => {
    const violation = findProtectedViolation(destAbs, guardRoots);
    if (violation !== null) {
      blocked.push({
        kind: 'guard',
        detail: `${label} ${destAbs} resolves under protected path ${violation}`,
        exitCode: EXIT_CODES.guard,
      });
    }
  };
  for (const root of report.roots) {
    if (root.symlink) {
      blocked.push({
        kind: 'guard',
        detail: `owned root ${root.destAbs} is a symlink; refusing to replace it`,
        exitCode: EXIT_CODES.guard,
      });
    }
    guardCheck('owned root', root.destAbs);
  }
  for (const file of report.ownedFiles) guardCheck('owned file', file.destAbs);
  for (const seed of report.seeds) guardCheck('seed', seed.destAbs);

  const actions: PlanAction[] = [];
  for (const root of report.roots) {
    if (root.status === 'match' || root.status === 'symlink') continue;
    if (root.gate !== null && options.allowGatedExtensions !== true) {
      actions.push({ kind: 'defer-gated', rootId: root.id, destAbs: root.destAbs, gate: root.gate });
      notes.push(
        `${root.id}: ${root.status} at ${root.destAbs}, deferred — ${root.gate} is not resolved for this target and no authority flag was given`,
      );
      continue;
    }
    actions.push({
      kind: 'replace-root',
      rootId: root.id,
      destAbs: root.destAbs,
      // An absent root reports every declared file in `missing`, and its `files`
      // list is empty, so both cases read from `missing`.
      added: [...root.missing],
      changed: [...root.corrupt],
      modeChanged: [...root.modeDrift],
      removed: [...root.retired],
    });
  }

  for (const file of report.ownedFiles) {
    if (file.status === 'match') continue;
    actions.push({
      kind: 'write-file',
      id: file.id,
      destAbs: file.destAbs,
      sourcePath: file.sourcePath,
      reason: file.status,
    });
  }

  for (const seed of report.seeds) {
    if (seed.present) {
      if (!seed.matchesSource) {
        notes.push(`${seed.destAbs}: space-owned seed differs from the source copy; kept byte-identical`);
      }
      continue;
    }
    actions.push({ kind: 'write-seed', id: seed.id, destAbs: seed.destAbs, sourcePath: seed.sourcePath });
  }

  if (report.stale?.isStale === true) {
    notes.push(
      `install record ${report.stale.recordedSha.slice(0, 12)} is behind the current ref ${report.stale.currentSha.slice(0, 12)}`,
    );
  }

  if (blocked.length > 0) {
    return {
      kind: 'blocked',
      actions,
      blocked,
      notes,
      exitCode: Math.min(...blocked.map((entry) => entry.exitCode)),
    };
  }

  const writes = actions.filter((action) => action.kind !== 'defer-gated');
  return { kind: writes.length === 0 ? 'no-op' : 'replace', actions, blocked, notes, exitCode: 0 };
}

// `lines` is the whole report and its last element is always the summary line: the
// acceptance rows are written as `...exit=<code>$` on the last line, so notes and
// prerequisites must not come after it.
export type CheckResult = { exitCode: number; lines: string[] };

export type CheckOptions = { notes?: string[] };

function rootLine(root: RootCheck): string[] {
  if (root.status === 'match') {
    return [`root ${root.id}: match (${root.files.length} files) ${root.destAbs}`];
  }
  if (root.status === 'absent') {
    const lines = [`root ${root.id}: absent ${root.destAbs}`];
    if (root.missing.length > 0) lines.push(`  missing: ${listLimit(root.missing)}`);
    return lines;
  }
  if (root.status === 'symlink') return [`root ${root.id}: SYMLINK (refused) ${root.destAbs}`];
  const lines = [`root ${root.id}: drift ${root.destAbs}`];
  if (root.missing.length > 0) lines.push(`  missing: ${listLimit(root.missing)}`);
  if (root.corrupt.length > 0) lines.push(`  corrupt: ${listLimit(root.corrupt)}`);
  if (root.modeDrift.length > 0) lines.push(`  wrong mode: ${listLimit(root.modeDrift)}`);
  if (root.foreign.length > 0) lines.push(`  foreign: ${listLimit(root.foreign)}`);
  if (root.foreignDirs.length > 0) lines.push(`  foreign directories: ${listLimit(root.foreignDirs)}`);
  if (root.retired.length > 0) lines.push(`  no longer shipped: ${listLimit(root.retired)}`);
  if (root.missingSeed.length > 0) lines.push(`  missing seed: ${listLimit(root.missingSeed)}`);
  return lines;
}

// The exit code names the failure class. Precedence is fixed and documented: a
// missing prerequisite outranks a stop condition, which outranks plain drift.
export function formatCheck(report: Report, options: CheckOptions = {}): CheckResult {
  const lines: string[] = [];
  const sha = report.resolved.shortSha;

  for (const missing of report.prerequisites.missing) lines.push(`prerequisite missing: ${missing}`);

  for (const root of report.roots) lines.push(...rootLine(root));

  for (const file of report.ownedFiles) {
    lines.push(
      file.status === 'match'
        ? `file ${file.id}: match ${file.destAbs}`
        : `file ${file.id}: ${file.status} ${file.destAbs}`,
    );
  }

  for (const seed of report.seeds) {
    if (!seed.present) lines.push(`seed ${seed.id}: absent ${seed.destAbs} (install writes it once)`);
    else if (!seed.matchesSource) {
      lines.push(`seed ${seed.id}: present, space-owned content kept ${seed.destAbs}`);
    } else lines.push(`seed ${seed.id}: present (source copy) ${seed.destAbs}`);
  }

  for (const root of foreignRoots(report)) {
    lines.push(
      `foreign path in ${root.destAbs}: ${listLimit(foreignEntries(root))} (stop condition: never deleted)`,
    );
  }
  for (const duplicate of report.duplicates) {
    lines.push(
      `duplicate extension ${duplicate.name}: ${duplicate.globalPath} and ${duplicate.projectPath} would both load`,
    );
  }

  if (report.identity === 'recorded') {
    if (!report.record.exists) {
      lines.push(`install record missing: ${report.record.path} (no recorded install to compare against)`);
    } else if (report.record.corrupt) {
      lines.push(`install record corrupt: ${report.record.path} (not readable as a record; install rewrites it)`);
    } else if (report.record.sha === null) {
      lines.push(`install record has no sha: ${report.record.path} (install rewrites it)`);
    } else {
      lines.push(
        `install record: sha=${report.record.shortSha ?? report.record.sha.slice(0, 12)} installed=${
          report.record.installedAt ?? 'unknown'
        } ${report.record.path}`,
      );
    }
    if (report.stale?.isStale === true) {
      lines.push(
        `stale: recorded ${report.stale.recordedSha.slice(0, 12)} is behind current ref ${report.stale.currentSha.slice(0, 12)}; a session would load the recorded copy until install runs`,
      );
    }
  }

  const drift =
    report.roots.some((root) => root.status !== 'match') ||
    report.ownedFiles.some((file) => file.status !== 'match') ||
    report.seeds.some((seed) => !seed.present) ||
    (report.identity === 'recorded' &&
      (!report.record.exists || report.record.corrupt || report.record.sha === null));

  let exitCode = 0;
  if (report.prerequisites.missing.length > 0) exitCode = EXIT_CODES.prerequisite;
  else if (foreignRoots(report).length > 0) exitCode = EXIT_CODES.foreign;
  else if (report.duplicates.length > 0) exitCode = EXIT_CODES.duplicate;
  else if (drift) exitCode = EXIT_CODES.drift;

  for (const note of options.notes ?? []) lines.push(`note: ${note}`);
  lines.push(`check: prerequisites checked: ${report.prerequisites.checked.join(', ')}`);
  lines.push(`check: ${exitCode === 0 ? 'pass' : 'fail'} sha=${sha} identity=${report.identity} exit=${exitCode}`);
  return { exitCode, lines };
}
