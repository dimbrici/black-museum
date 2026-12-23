// P2 inspect half: one inspection shared by both verbs. It hashes every
// destination this tool owns against the fetched payload, detects files present in
// an owned root that the payload does not explain (foreign, a stop condition),
// detects an extension Pi would load twice, checks prerequisites, and reads the
// install record used by the "recorded" comparison identity.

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
  TABLE_VERSION,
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
  whichBinary,
} from './util.ts';

// Gate 2 is open: the comparison identity is a parameter supplied by the caller,
// never a default chosen here.
export type CheckIdentity = 'recorded' | 'current-ref';

export const CHECK_IDENTITIES: CheckIdentity[] = ['recorded', 'current-ref'];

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
  gate: string | null;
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
  identity: CheckIdentity;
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
  context: { home: string; project: string; identity: CheckIdentity },
): Expected {
  const table = loadOwnedTable();
  const home = path.resolve(context.home);
  const shaOfSource = (sourcePath: string): string =>
    payload.files.find((file) => file.sourcePath === sourcePath)?.sha256 ?? '';

  const roots: ExpectedRoot[] = table.roots.map((root) => ({
    id: root.id,
    destAbs: mapSourceToDest(root, home),
    gate: root.gate ?? null,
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
    identity: context.identity,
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
  gate: string | null;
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

export type RecordCheck = {
  path: string;
  exists: boolean;
  // A record file that is present but cannot be read as a record is corruption,
  // not absence: `check` says so, and `install` repairs it rather than reporting
  // a fresh install as having no record at all.
  corrupt: boolean;
  tableVersion: string | null;
  sha: string | null;
  shortSha: string | null;
  installedAt: string | null;
  // What the last run installed. Empty for a record of an earlier bm version.
  files: InstalledFiles;
};

export type DuplicateCheck = {
  name: string;
  globalPath: string;
  projectPath: string;
};

export type PrerequisiteReport = { missing: string[]; present: string[]; checked: string[] };

export type Report = {
  home: string;
  project: string;
  frameworkHome: string;
  resolved: Payload['resolved'];
  identity: CheckIdentity;
  prerequisites: PrerequisiteReport;
  roots: RootCheck[];
  ownedFiles: OwnedFileCheck[];
  seeds: SeedCheck[];
  extensions: { destAbs: string; names: string[]; foreign: string[]; present: boolean };
  duplicates: DuplicateCheck[];
  record: RecordCheck;
  stale: { recordedSha: string; currentSha: string; isStale: boolean } | null;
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

export function readInstallRecord(home: string): RecordCheck {
  const recordPath = installRecordPath(home);
  const raw = readJsonIfExists(recordPath);
  const asRecord = raw !== null && typeof raw === 'object' ? (raw as Record<string, unknown>) : null;
  return {
    path: recordPath,
    exists: exists(recordPath),
    corrupt: exists(recordPath) && asRecord === null,
    tableVersion: typeof asRecord?.tableVersion === 'string' ? asRecord.tableVersion : null,
    sha: typeof asRecord?.sha === 'string' ? asRecord.sha : null,
    shortSha: typeof asRecord?.shortSha === 'string' ? asRecord.shortSha : null,
    installedAt: typeof asRecord?.installedAt === 'string' ? asRecord.installedAt : null,
    files: installedFiles(asRecord?.files),
  };
}

export type PrerequisiteEnv = Record<string, string | undefined>;

// Prerequisite list is fixed here (plan §4 P2): git, node, and the resolved home's
// launcher directory on PATH.
export function checkPrerequisites(home: string, env: PrerequisiteEnv): PrerequisiteReport {
  const launcherDir = path.join(path.resolve(home), '.local', 'bin');
  const checked: string[] = ['git', 'node', launcherDir];
  const missing: string[] = [];
  const present: string[] = [];
  for (const binary of ['git', 'node']) {
    if (whichBinary(binary, env) === null) missing.push(binary);
    else present.push(binary);
  }
  const pathEntries = (env.PATH ?? '')
    .split(path.delimiter)
    .filter((entry) => entry !== '')
    .map((entry) => path.resolve(entry));
  if (pathEntries.includes(path.resolve(launcherDir))) present.push(launcherDir);
  else missing.push(`${launcherDir} (not on PATH)`);
  return { missing, present, checked };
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
    gate: root.gate,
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

export type InspectOptions = {
  env?: PrerequisiteEnv;
  stale?: { recordedSha: string; currentSha: string } | null;
};

export function inspectHome(expected: Expected, options: InspectOptions = {}): Report {
  const env = options.env ?? process.env;
  const record = readInstallRecord(expected.home);
  const roots = expected.roots.map((root) => checkRoot(root, record.files[root.id] ?? {}));
  const extensionRoot = expected.roots.find((root) => root.id === 'extensions');
  const extensionCheck = roots.find((root) => root.id === 'extensions');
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
    frameworkHome: expected.frameworkHome,
    resolved: expected.resolved,
    identity: expected.identity,
    prerequisites: checkPrerequisites(expected.home, env),
    roots,
    ownedFiles: expected.ownedFiles.map(checkOwnedFile),
    seeds: expected.seeds.map(checkSeed),
    extensions: {
      destAbs: globalExtensionRoot,
      names: [...globalNames].sort(),
      // Every path in the extensions root the payload does not explain, including
      // nested ones, because folder replacement would remove all of them.
      foreign: extensionCheck === undefined ? [] : [...extensionCheck.foreign, ...extensionCheck.foreignDirs],
      present: extensionCheck?.present ?? false,
    },
    duplicates,
    record,
    stale:
      options.stale === undefined || options.stale === null
        ? null
        : {
            recordedSha: options.stale.recordedSha,
            currentSha: options.stale.currentSha,
            isStale: options.stale.recordedSha !== options.stale.currentSha,
          },
  };
}

export function tableVersion(): string {
  return TABLE_VERSION;
}
