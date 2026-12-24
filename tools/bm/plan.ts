// P2 plan half: turn an inspection into a decision. `planApply` decides
// no-op / replace / blocked and names every action.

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

export type PlanAction = ReplaceRootAction | WriteFileAction | WriteSeedAction;

export type BlockedReason = {
  kind: 'foreign' | 'duplicate' | 'guard';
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

export function planApply(report: Report): Plan {
  const blocked: BlockedReason[] = [];
  const notes: string[] = [];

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

  if (blocked.length > 0) {
    return {
      kind: 'blocked',
      actions,
      blocked,
      notes,
      exitCode: Math.min(...blocked.map((entry) => entry.exitCode)),
    };
  }

  return { kind: actions.length === 0 ? 'no-op' : 'replace', actions, blocked, notes, exitCode: 0 };
}
