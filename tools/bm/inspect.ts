// P2 inspect half: one inspection of the home. It hashes every
// destination this tool owns against the fetched payload, detects files present in
// an owned root that the payload does not explain (foreign, a stop condition),
// and detects an extension Pi would load twice.

import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  extensionNames,
  frameworkHomeOf,
  installRecordPath,
  loadOwnedTable,
  mapSourceToDest,
  projectExtensionRoot,
  seedRelsForRoot,
} from './map.ts';
import type { Payload } from './source.ts';
import {
  exists,
  isExecutable,
  isSymlink,
  readJsonIfExists,
  sha256OfFile,
  snapshotDirs,
  walkTree,
} from './util.ts';

export type ExpectedFile = {
  rel: string;
  destAbs: string;
  sourcePath: string;
  sha256: string;
  exec: boolean;
};

export type ExpectedRoot = {
  id: string;
  destAbs: string;
  // Destination-relative paths a seed may occupy inside this root. Absent from a
  // clean root is a failure; present with space-edited content is not drift.
  seedRels: string[];
  files: ExpectedFile[];
};

export type ExpectedOwnedFile = {
  id: string;
  destAbs: string;
  sourcePath: string;
  sha256: string;
  mode: number;
};

export type ExpectedSeed = {
  id: string;
  destAbs: string;
  sourcePath: string;
  sha256: string;
};

export type Expected = {
  resolved: Payload['resolved'];
  home: string;
  project: string;
  frameworkHome: string;
  roots: ExpectedRoot[];
  ownedFiles: ExpectedOwnedFile[];
  seeds: ExpectedSeed[];
  recordAbs: string;
};

export function expectedFromPayload(
  payload: Payload,
  context: { home: string; project: string },
): Expected {
  const table = loadOwnedTable();
  const home = path.resolve(context.home);
  const shaOfSource = (sourcePath: string): string =>
    payload.files.find((file) => file.sourcePath === sourcePath)?.sha256 ?? '';

  const roots: ExpectedRoot[] = table.roots.map((root) => ({
    id: root.id,
    destAbs: mapSourceToDest(root, home),
    seedRels: seedRelsForRoot(root, home),
    files: payload.files
      .filter((file) => file.rootId === root.id)
      .map((file) => ({
        rel: file.relInRoot,
        destAbs: path.join(mapSourceToDest(root, home), file.relInRoot),
        sourcePath: file.sourcePath,
        sha256: file.sha256,
        exec: file.exec,
      }))
      .sort((a, b) => a.rel.localeCompare(b.rel)),
  }));

  return {
    resolved: payload.resolved,
    home,
    project: path.resolve(context.project),
    frameworkHome: frameworkHomeOf(home),
    roots,
    ownedFiles: table.files.map((file) => ({
      id: file.id,
      destAbs: mapSourceToDest(file, home),
      sourcePath: file.source,
      sha256: shaOfSource(file.source),
      mode: file.mode,
    })),
    seeds: table.seeds.map((seed) => ({
      id: seed.id,
      destAbs: path.join(frameworkHomeOf(home), seed.destRel),
      sourcePath: seed.source,
      sha256: shaOfSource(seed.source),
    })),
    recordAbs: installRecordPath(home),
  };
}

export type FileStatus = 'match' | 'missing' | 'corrupt' | 'mode';

export type FileCheck = { rel: string; abs: string; status: FileStatus; actualSha: string | null };

export type RootStatus = 'match' | 'absent' | 'drift' | 'symlink';

export type RootCheck = {
  id: string;
  destAbs: string;
  present: boolean;
  symlink: boolean;
  status: RootStatus;
  files: FileCheck[];
  missing: string[];
  corrupt: string[];
  modeDrift: string[];
  foreign: string[];
  foreignDirs: string[];
  // Files and folders an earlier run installed and this payload no longer ships.
  retired: string[];
  missingSeed: string[];
};

export type OwnedFileCheck = {
  id: string;
  destAbs: string;
  sourcePath: string;
  status: FileStatus;
  actualSha: string | null;
};

export type SeedCheck = {
  id: string;
  destAbs: string;
  sourcePath: string;
  present: boolean;
  matchesSource: boolean;
  actualSha: string | null;
  sourceSha: string;
};

// Per root id: the sha256 of each installed file, by its path in that root.
export type InstalledFiles = Record<string, Record<string, string>>;

export type InstallRecord = {
  sha: string | null;
  // What the last run installed. Empty for a record of an earlier bm version.
  files: InstalledFiles;
};

export type DuplicateCheck = {
  name: string;
  globalPath: string;
  projectPath: string;
};

export type Report = {
  home: string;
  project: string;
  roots: RootCheck[];
  ownedFiles: OwnedFileCheck[];
  seeds: SeedCheck[];
  duplicates: DuplicateCheck[];
};

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

// Anything that is not a path with its sha is dropped: such a file counts as not ours.
function installedFiles(raw: unknown): InstalledFiles {
  if (!isObject(raw)) return {};
  const out: InstalledFiles = {};
  for (const [rootId, files] of Object.entries(raw)) {
    if (!isObject(files)) continue;
    out[rootId] = Object.fromEntries(
      Object.entries(files).filter((entry): entry is [string, string] => typeof entry[1] === 'string'),
    );
  }
  return out;
}

// A missing or unreadable record reads as empty, and the next install writes it anew.
export function readInstallRecord(home: string): InstallRecord {
  const raw = readJsonIfExists(installRecordPath(home));
  const record = isObject(raw) ? raw : {};
  return {
    sha: typeof record.sha === 'string' ? record.sha : null,
    files: installedFiles(record.files),
  };
}

function parentDirs(rels: Iterable<string>): Set<string> {
  const dirs = new Set<string>();
  for (const rel of rels) {
    const parts = rel.split('/');
    for (let i = 1; i < parts.length; i += 1) dirs.add(parts.slice(0, i).join('/'));
  }
  return dirs;
}

// One owned root, compared file by file against the payload. A path present on
// disk that neither the payload nor the seed table explains is foreign: folder
// replacement would delete it, so it is a stop condition, reported by name. The
// exception is a file an earlier run installed and nobody edited since: it is
// retired, and the replacement may drop it.
function checkRoot(root: ExpectedRoot, installed: Record<string, string>): RootCheck {
  const base: RootCheck = {
    id: root.id,
    destAbs: root.destAbs,
    present: exists(root.destAbs),
    symlink: isSymlink(root.destAbs),
    status: 'absent',
    files: [],
    missing: [],
    corrupt: [],
    modeDrift: [],
    foreign: [],
    foreignDirs: [],
    retired: [],
    missingSeed: [],
  };
  if (base.symlink) return { ...base, status: 'symlink' };
  if (!base.present) {
    return {
      ...base,
      status: 'absent',
      missing: root.files.map((file) => file.rel),
      missingSeed: [...root.seedRels],
    };
  }

  const actual = new Map(walkTree(root.destAbs).map((entry) => [entry.rel, entry]));
  const expectedRels = new Set(root.files.map((file) => file.rel));
  const seedRels = new Set(root.seedRels);

  const expectedDirs = parentDirs(expectedRels);
  const installedDirs = parentDirs(Object.keys(installed));

  for (const file of root.files) {
    const entry = actual.get(file.rel);
    if (!entry || entry.kind !== 'file') {
      base.files.push({ rel: file.rel, abs: file.destAbs, status: 'missing', actualSha: null });
      base.missing.push(file.rel);
      continue;
    }
    const actualSha = sha256OfFile(entry.abs);
    if (actualSha !== file.sha256) {
      base.files.push({ rel: file.rel, abs: file.destAbs, status: 'corrupt', actualSha });
      base.corrupt.push(file.rel);
      continue;
    }
    if (entry.exec !== file.exec) {
      base.files.push({ rel: file.rel, abs: file.destAbs, status: 'mode', actualSha });
      base.modeDrift.push(file.rel);
      continue;
    }
    base.files.push({ rel: file.rel, abs: file.destAbs, status: 'match', actualSha });
  }

  for (const rel of seedRels) {
    if (!actual.has(rel)) base.missingSeed.push(rel);
  }

  for (const entry of actual.values()) {
    if (expectedRels.has(entry.rel) || seedRels.has(entry.rel)) continue;
    const untouched = entry.kind === 'file' && installed[entry.rel] === sha256OfFile(entry.abs);
    (untouched ? base.retired : base.foreign).push(entry.rel);
  }
  for (const dir of snapshotDirs(root.destAbs)) {
    if (expectedDirs.has(dir)) continue;
    // A file of someone else in there is foreign itself, so it still stops the run.
    (installedDirs.has(dir) ? base.retired : base.foreignDirs).push(dir);
  }
  base.foreign.sort();
  base.foreignDirs.sort();
  base.retired.sort();

  const clean =
    base.missing.length === 0 &&
    base.corrupt.length === 0 &&
    base.modeDrift.length === 0 &&
    base.foreign.length === 0 &&
    base.foreignDirs.length === 0 &&
    base.retired.length === 0 &&
    base.missingSeed.length === 0;
  return { ...base, status: clean ? 'match' : 'drift' };
}

function checkOwnedFile(expected: ExpectedOwnedFile): OwnedFileCheck {
  const id = expected.id;
  const destAbs = expected.destAbs;
  const sourcePath = expected.sourcePath;
  if (!exists(destAbs) || isSymlink(destAbs)) {
    return { id, destAbs, sourcePath, status: 'missing', actualSha: null };
  }
  const actualSha = sha256OfFile(destAbs);
  if (actualSha !== expected.sha256) return { id, destAbs, sourcePath, status: 'corrupt', actualSha };
  if (!isExecutable(fs.statSync(destAbs).mode)) return { id, destAbs, sourcePath, status: 'mode', actualSha };
  return { id, destAbs, sourcePath, status: 'match', actualSha };
}

// A seed is space-owned: present means kept, whatever its content. Only absence is
// a condition the installer acts on, and it acts once.
function checkSeed(expected: ExpectedSeed): SeedCheck {
  if (!exists(expected.destAbs) || isSymlink(expected.destAbs)) {
    return {
      id: expected.id,
      destAbs: expected.destAbs,
      sourcePath: expected.sourcePath,
      present: false,
      matchesSource: false,
      actualSha: null,
      sourceSha: expected.sha256,
    };
  }
  const actualSha = sha256OfFile(expected.destAbs);
  return {
    id: expected.id,
    destAbs: expected.destAbs,
    sourcePath: expected.sourcePath,
    present: true,
    matchesSource: actualSha === expected.sha256,
    actualSha,
    sourceSha: expected.sha256,
  };
}

export function inspectHome(expected: Expected): Report {
  const record = readInstallRecord(expected.home);
  const roots = expected.roots.map((root) => checkRoot(root, record.files[root.id] ?? {}));
  const extensionRoot = expected.roots.find((root) => root.id === 'extensions');
  const globalExtensionRoot = extensionRoot?.destAbs ?? '';
  const projectRoot = projectExtensionRoot(expected.project);
  const globalNames = new Set(extensionNames(globalExtensionRoot));
  const duplicates: DuplicateCheck[] = extensionNames(projectRoot)
    .filter((name) => globalNames.has(name))
    .map((name) => ({
      name,
      globalPath: path.join(globalExtensionRoot, name),
      projectPath: path.join(projectRoot, name),
    }));

  return {
    home: expected.home,
    project: expected.project,
    roots,
    ownedFiles: expected.ownedFiles.map(checkOwnedFile),
    seeds: expected.seeds.map(checkSeed),
    duplicates,
  };
}
