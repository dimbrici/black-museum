// The single owned-path table (plan §3). Every destination this tool may write,
// every protected path it must never write, and the mapping between the fetched
// ref and the installed tree are declared here and consumed from here.

import * as fs from 'node:fs';
import * as path from 'node:path';
import { BmError, isUnder, sha256OfFile, walkTree } from './util.ts';

export const TABLE_VERSION = 'bm-owned-table/v1';

export type OwnedBase = 'frameworkHome' | 'home';

// A selection is one source location and the rule that picks files out of it.
// `relInRoot` of a picked file is its path relative to `from`, so a file listed
// by name lands at the root's top level.
export type Selection = { from: string; depth: 'recursive' } | { from: string; files: string[] };

export type OwnedRoot = {
  id: string;
  base: OwnedBase;
  destRel: string;
  selections: Selection[];
  // Gated roots are inspected by every verb but only written when the caller
  // supplies explicit authority (Gate 1, QP-009 / T248).
  gate?: string;
};

export type OwnedFile = {
  id: string;
  base: OwnedBase;
  source: string;
  destRel: string;
  mode: number;
};

export type SeedFile = {
  id: string;
  source: string;
  destRel: string;
};

export type ExcludedSource = {
  source: string;
  reason: string;
};

export const FRAMEWORK_HOME_REL = '.pi/agent/orch/framework';

export const OWNED_ROOTS: OwnedRoot[] = [
  {
    id: 'roles',
    base: 'frameworkHome',
    destRel: '.planning/orch/roles',
    selections: [
      {
        // The seeds are space-owned: created once, never replaced with the root.
        // They are skipped here because each is declared once, in SEEDED_FILES.
        from: 'framework/roles',
        depth: 'recursive',
      },
      { from: 'framework/helpers', files: ['start-agent.sh', 'routing_lookup.py', 'resolve_skills.py', 'package_file.py', 'check_report.py', 'change_checks.py', 'check_family.py', 'merge_package.py', 'review_snapshot.py', 'build_brief.py', 'choose_route.py', 'risk_answers.py', 'checks_record.py', 'record_review.py', 'review_cases.py', 'open_package.py', 'own_work.py', 'prepare_worktree.py', 'check_plan.py', 'check_baseline.py', 'check_spec_refs.py', 'check_metrics.py'] },
    ],
  },
  {
    id: 'skills',
    base: 'frameworkHome',
    destRel: '.planning/orch/skills',
    selections: [{ from: 'framework/skills', depth: 'recursive' }],
  },
  {
    id: 'extensions',
    base: 'home',
    destRel: '.pi/agent/extensions',
    selections: [{ from: 'pi-extensions', depth: 'recursive' }],
    gate: 'Gate 1 (QP-009 / T248): extension deploy authority',
  },
];

export const OWNED_FILES: OwnedFile[] = [
  {
    id: 'relay-lib',
    base: 'frameworkHome',
    source: 'framework/helpers/relay-lib.sh',
    destRel: '.planning/orch/relay-lib.sh',
    mode: 0o755,
  },
  {
    id: 'relay-template',
    base: 'frameworkHome',
    source: 'framework/helpers/relay-template.sh',
    destRel: '.planning/orch/relay-template.sh',
    mode: 0o755,
  },
];

export const ROUTING_SEED: SeedFile = {
  id: 'routing',
  source: 'framework/roles/models.yaml',
  destRel: '.planning/orch/roles/models.yaml',
};

export const SEEDED_FILES: SeedFile[] = [
  ROUTING_SEED,
  {
    id: 'checks',
    source: 'framework/roles/checks.yaml',
    destRel: '.planning/orch/roles/checks.yaml',
  },
];

export const EXCLUDED_SOURCES: ExcludedSource[] = [
  { source: 'docs', reason: 'supporting documentation, excluded from the runtime payload' },
  { source: 'README.md', reason: 'repository entry point, excluded from the runtime payload' },
];

// Produced records. The installer never writes, never removes, and the guard in
// apply.ts asserts this at runtime instead of trusting the layout.
export const PROTECTED_PATHS: string[] = [
  '.planning/ledger',
  '.planning/specs',
  '.planning/decisions',
  '.planning/docs',
  '.planning/workflow',
  '.planning/orch/handoffs',
];

export const INSTALL_RECORD_REL = '.planning/orch/install-record.json';

export function frameworkHomeOf(home: string): string {
  return path.join(path.resolve(home), FRAMEWORK_HOME_REL);
}

export function baseDirOf(base: OwnedBase, home: string): string {
  return base === 'home' ? path.resolve(home) : frameworkHomeOf(home);
}

export function loadOwnedTable(): { roots: OwnedRoot[]; files: OwnedFile[]; seeds: SeedFile[]; excluded: ExcludedSource[] } {
  // Fresh copies: callers must not be able to mutate the table in place.
  return structuredClone({
    roots: OWNED_ROOTS,
    files: OWNED_FILES,
    seeds: SEEDED_FILES,
    excluded: EXCLUDED_SOURCES,
  });
}

export function mapSourceToDest(entry: { destRel: string; base: OwnedBase }, home: string): string {
  return path.join(baseDirOf(entry.base, home), entry.destRel);
}

export function installRecordPath(home: string): string {
  return path.join(frameworkHomeOf(home), INSTALL_RECORD_REL);
}

// Protected roots are enforced in both places a `.planning/` tree can exist:
// the framework home and the consumer project.
export function protectedRoots(home: string, project: string): string[] {
  const bases = [frameworkHomeOf(home), path.resolve(project)];
  const roots: string[] = [];
  for (const base of bases) {
    for (const rel of PROTECTED_PATHS) roots.push(path.join(base, rel));
  }
  return roots;
}

export function findProtectedViolation(targetAbs: string, roots: string[]): string | null {
  const resolved = path.resolve(targetAbs);
  for (const root of roots) {
    const resolvedRoot = path.resolve(root);
    if (resolved === resolvedRoot || isUnder(resolved, resolvedRoot)) return resolvedRoot;
  }
  return null;
}

// The single runtime guard: refuse any write whose path resolves under a
// protected record directory.
export function assertWritable(targetAbs: string, roots: string[]): void {
  const violation = findProtectedViolation(targetAbs, roots);
  if (violation !== null) {
    throw new BmError(
      'guard',
      `refusing to write ${targetAbs}: it resolves under protected path ${violation}`,
    );
  }
}

export type RepoFile = {
  sourcePath: string; // repo-relative, posix separators
  rootId: string | null; // owning root id, or null for an owned single file / seed
  relInRoot: string; // destination path inside the root (posix separators)
  sha256: string;
  exec: boolean;
  mode: number;
};

type Picked = { sourcePath: string; relInRoot: string };

function toPosix(value: string): string {
  return value.split(path.sep).join('/');
}

function isExcluded(relPath: string, excluded: ExcludedSource[]): boolean {
  return excluded.some((entry) => relPath === entry.source || relPath.startsWith(`${entry.source}/`));
}

function pickFromSelection(
  repoRoot: string,
  selection: Selection,
  excluded: ExcludedSource[],
  seedSources: Set<string>,
): Picked[] {
  const fromAbs = path.join(repoRoot, selection.from);
  if ('files' in selection) {
    return selection.files.map((name) => {
      const sourcePath = `${selection.from}/${name}`;
      if (!fs.existsSync(path.join(repoRoot, sourcePath))) {
        throw new BmError('fetch', `payload incomplete: ${sourcePath} is missing from the fetched ref`);
      }
      return { sourcePath, relInRoot: name };
    });
  }
  if (!fs.existsSync(fromAbs)) {
    throw new BmError('fetch', `payload incomplete: source directory ${selection.from} is missing from the fetched ref`);
  }
  const entries = walkTree(fromAbs).filter((entry) => entry.kind === 'file');
  const picked: Picked[] = [];
  for (const entry of entries) {
    const sourcePath = `${selection.from}/${entry.rel}`;
    if (isExcluded(sourcePath, excluded)) continue;
    // Skill tests sit beside their scripts in the repo; they are not runtime payload.
    if (entry.rel.split('/').some((part) => part === 'tests' || part === 'test')) continue;
    // A seed is declared once, in SEEDED_FILES, and is never part of a replaced root.
    if (seedSources.has(sourcePath)) continue;
    picked.push({ sourcePath, relInRoot: entry.rel });
  }
  picked.sort((a, b) => a.relInRoot.localeCompare(b.relInRoot));
  return picked;
}

// Read the payload selection out of a checked-out ref. Throws a named fetch
// failure when a declared source is missing, so a broken ref can never be
// installed as a silently smaller tree.
export function collectPayload(repoRoot: string): RepoFile[] {
  return collect(repoRoot, () => true);
}

// The repo-mode payload: everything collectPayload selects except the roots based
// on the machine home (the extensions root), which repo mode never installs (R8).
// The package tarball ships exactly these source paths, so a directory holding
// only them is a complete repo-mode framework root.
export function collectRepoPayload(repoRoot: string): RepoFile[] {
  return collect(repoRoot, (root) => root.base !== 'home');
}

function collect(repoRoot: string, includeRoot: (root: OwnedRoot) => boolean): RepoFile[] {
  const table = loadOwnedTable();
  const seedSources = new Set(table.seeds.map((seed) => seed.source));
  const files: RepoFile[] = [];
  for (const root of table.roots) {
    if (!includeRoot(root)) continue;
    for (const selection of root.selections) {
      for (const picked of pickFromSelection(repoRoot, selection, table.excluded, seedSources)) {
        files.push(describeRepoFile(repoRoot, picked.sourcePath, root.id, picked.relInRoot));
      }
    }
  }
  for (const owned of table.files) {
    if (!fs.existsSync(path.join(repoRoot, owned.source))) {
      throw new BmError('fetch', `payload incomplete: ${owned.source} is missing from the fetched ref`);
    }
    files.push(describeRepoFile(repoRoot, owned.source, null, path.basename(owned.destRel)));
  }
  for (const seed of table.seeds) {
    if (!fs.existsSync(path.join(repoRoot, seed.source))) {
      throw new BmError('fetch', `payload incomplete: ${seed.source} is missing from the fetched ref`);
    }
    files.push(describeRepoFile(repoRoot, seed.source, null, path.basename(seed.destRel)));
  }
  const seen = new Set<string>();
  for (const file of files) {
    if (seen.has(file.sourcePath)) {
      throw new BmError('internal', `owned-path table maps ${file.sourcePath} more than once`);
    }
    seen.add(file.sourcePath);
  }
  return files;
}

function describeRepoFile(
  repoRoot: string,
  sourcePath: string,
  rootId: string | null,
  relInRoot: string,
): RepoFile {
  const abs = path.join(repoRoot, toPosix(sourcePath));
  const st = fs.statSync(abs);
  return {
    sourcePath,
    rootId,
    relInRoot: toPosix(relInRoot),
    sha256: sha256OfFile(abs),
    exec: (st.mode & 0o111) !== 0,
    mode: st.mode & 0o777,
  };
}

// Destination-relative positions for each table entry, resolved against a home.
export function destinationsFor(home: string): {
  frameworkHome: string;
  roots: Array<{ root: OwnedRoot; destAbs: string }>;
  files: Array<{ file: OwnedFile; destAbs: string }>;
  seeds: Array<{ seed: SeedFile; destAbs: string }>;
  recordAbs: string;
} {
  const table = loadOwnedTable();
  return {
    frameworkHome: frameworkHomeOf(home),
    roots: table.roots.map((root) => ({ root, destAbs: mapSourceToDest(root, home) })),
    files: table.files.map((file) => ({ file, destAbs: mapSourceToDest(file, home) })),
    seeds: table.seeds.map((seed) => ({
      seed,
      destAbs: mapSourceToDest({ destRel: seed.destRel, base: 'frameworkHome' }, home),
    })),
    recordAbs: installRecordPath(home),
  };
}

// Names present at the top level of an extension root. Pi discovers one level
// deep, so a name is the unit that a session would register twice.
export function extensionNames(rootAbs: string): string[] {
  if (!fs.existsSync(rootAbs)) return [];
  return fs
    .readdirSync(rootAbs)
    .filter((name) => !name.startsWith('.'))
    .sort();
}

// Destination-relative paths that may live inside an owned root without being part
// of the payload: the seeds. Derived from SEEDED_FILES, never listed twice.
export function seedRelsForRoot(root: OwnedRoot, home: string): string[] {
  const table = loadOwnedTable();
  const rootAbs = mapSourceToDest(root, home);
  const rels: string[] = [];
  for (const seed of table.seeds) {
    const seedAbs = path.join(frameworkHomeOf(home), seed.destRel);
    if (!isUnder(seedAbs, rootAbs)) continue;
    rels.push(path.relative(rootAbs, seedAbs).split(path.sep).join('/'));
  }
  return rels;
}

// Assertions the table must satisfy before any write depends on it. Runs at apply
// preflight: a table edit that would let a write reach a protected record path, or
// that maps two entries to one destination, stops the run instead of the run
// stopping the records.
export function tableSelfCheck(home: string, project: string): string[] {
  const problems: string[] = [];
  const guard = protectedRoots(home, project);
  const dests: string[] = [];
  const record = (label: string, abs: string) => {
    dests.push(abs);
    const violation = findProtectedViolation(abs, guard);
    if (violation !== null) problems.push(`${label} resolves under protected path ${violation}`);
  };
  for (const root of destinationsFor(home).roots) record(`root ${root.root.id}`, root.destAbs);
  for (const file of destinationsFor(home).files) record(`file ${file.file.id}`, file.destAbs);
  for (const seed of destinationsFor(home).seeds) record(`seed ${seed.seed.id}`, seed.destAbs);
  const seen = new Set<string>();
  for (const dest of dests) {
    if (seen.has(dest)) problems.push(`two table entries map to the same destination: ${dest}`);
    seen.add(dest);
  }
  return problems;
}

export function projectExtensionRoot(project: string): string {
  return path.join(path.resolve(project), '.pi/extensions');
}

// Repo mode touches one repository only, so it enforces the space-owned
// directories of that repository and nothing about a machine home.
export function projectProtectedRoots(project: string): string[] {
  const base = path.resolve(project);
  return PROTECTED_PATHS.map((rel) => path.join(base, rel));
}
