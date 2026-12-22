// Repo mode: `bm init` and `bm check` for one consumer repository.
//
// The machine setup (`bm update`, run by npm's postinstall) puts the framework in the
// home once. A repository only points at it: `.planning/orch/` holds links into the
// home, the repo's own seeds (`roles/models.yaml` and `roles/checks.yaml`, written once,
// never overwritten) and a managed block in `.gitignore`. Because the repo holds links,
// upgrading the CLI upgrades every repo at once and no repo keeps a stale copy.
//
// If the machine setup is missing or stale (npm ran with --ignore-scripts, or the
// CLI was upgraded without it), `init` runs the same update before it links.

import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import {
  checkNodeFloor,
  requireGit,
  type Sink,
} from './framework-root.ts';
import { localPayload } from './local-source.ts';
import { machineIsCurrent, runUpdate, type MachineOptions } from './machine.ts';
import {
  assertWritable,
  frameworkHomeOf,
  loadOwnedTable,
  projectProtectedRoots,
  ROUTING_SEED,
  SEEDED_FILES,
  type RepoFile,
  type SeedFile,
} from './map.ts';
import { declaredRoles, routingDriftLines } from './routing.ts';
import {
  EXIT_CODES,
  BmError,
  ensureDir,
  exists,
  isSymlink,
  readJsonIfExists,
  readTextIfExists,
  removeTree,
  walkTree,
  writeFileAtomic,
} from './util.ts';


export type { Sink } from './framework-root.ts';
export { NODE_FLOOR, checkNodeFloor, INSTALLED_FRAMEWORK_MARKER, readInstalledShortSha } from './framework-root.ts';

const ORCH_REL = '.planning/orch';
const ROUTING_REL = ROUTING_SEED.destRel;
const PROJECT_SKILLS_REL = '.agents/skills';
const LEGACY_RECORD_REL = `${ORCH_REL}/init-record.json`;
const BLOCK_START = '# bm: machine-local files (managed by `bm init`)';
const BLOCK_END = '# bm: end';

export type RepoContext = {
  project: string;
  frameworkRepo: string;
  ref: string;
  home: string;
  dryRun: boolean;
  overwrite: boolean;
  machine: MachineOptions;
  sink: Sink;
};

export type RepoRun = { exitCode: number };

export function repoExitCode(error: unknown): number {
  if (error instanceof BmError) {
    if (['prerequisite', 'drift', 'foreign', 'duplicate', 'guard', 'fetch', 'apply'].includes(error.kind)) {
      return EXIT_CODES[error.kind];
    }
  }
  return EXIT_CODES.internal;
}

function absInProject(project: string, destRel: string): string {
  return path.join(project, ...destRel.split('/'));
}

function assertProject(project: string): void {
  if (!exists(project) || !fs.statSync(project).isDirectory()) {
    throw new BmError('prerequisite', `not a consumer repository: ${project} is not a directory`);
  }
}

function assertRepoWritable(project: string, destRel: string): void {
  assertWritable(absInProject(project, destRel), projectProtectedRoots(project));
}

function contentOf(abs: string): string | null {
  try {
    return fs.readFileSync(abs, 'utf8');
  } catch {
    return null;
  }
}

function skillNameOf(skillMdAbs: string, fallback: string): string {
  const text = contentOf(skillMdAbs) ?? '';
  const match = /^---\r?\n([\s\S]*?)\r?\n---/m.exec(text);
  if (match !== null) {
    for (const line of match[1].split(/\r?\n/)) {
      const nameMatch = /^name:\s*(.+?)\s*$/.exec(line);
      if (nameMatch !== null) return nameMatch[1].replace(/^['"]|['"]$/g, '');
    }
  }
  return fallback;
}

// The skill-name scan R6 asks for: what Pi would discover in `<project>/.agents/skills/`,
// compared against the skill names the payload installs into `.planning/orch/skills/`.
export function duplicateSkillNames(
  project: string,
  entries: Array<{ destRel: string; sourceAbs: string }>,
): Array<{ name: string; projectPath: string; frameworkPath: string }> {
  const skillsRoot = absInProject(project, PROJECT_SKILLS_REL);
  const projectNames = new Map<string, string>();
  for (const walked of walkTree(skillsRoot)) {
    if (walked.kind !== 'file' || path.posix.basename(walked.rel) !== 'SKILL.md') continue;
    const dir = walked.rel.split('/')[0] ?? '';
    if (dir === '' || walked.rel !== `${dir}/SKILL.md`) continue;
    const name = skillNameOf(walked.abs, dir);
    if (!projectNames.has(name)) projectNames.set(name, walked.abs);
  }

  const frameworkNames = new Map<string, string>();
  const prefix = '.planning/orch/skills/';
  for (const entry of entries) {
    if (!entry.destRel.startsWith(prefix)) continue;
    const rest = entry.destRel.slice(prefix.length);
    const dir = rest.split('/')[0] ?? '';
    if (dir === '' || rest !== `${dir}/SKILL.md`) continue;
    const name = skillNameOf(entry.sourceAbs, dir);
    if (!frameworkNames.has(name)) frameworkNames.set(name, entry.sourceAbs);
  }

  const found: Array<{ name: string; projectPath: string; frameworkPath: string }> = [];
  for (const [name, projectPath] of [...projectNames].sort(([a], [b]) => a.localeCompare(b))) {
    const frameworkPath = frameworkNames.get(name);
    if (frameworkPath !== undefined) found.push({ name, projectPath, frameworkPath });
  }
  return found;
}


// ------------------------------------------------------------------------- plan

type Link = { destRel: string; target: string };

// `sourceAbs` is null when the framework declares no such seed.
type PlannedSeed = SeedFile & { sourceAbs: string | null; present: boolean };

type RepoPlan = {
  links: Link[];
  seeds: PlannedSeed[];
  seedText: string | null;
  frameworkRouting: string | null;
  skillEntries: Array<{ destRel: string; sourceAbs: string }>;
};

function lstatOrNull(abs: string): fs.Stats | null {
  try {
    return fs.lstatSync(abs);
  } catch {
    return null;
  }
}

// What the repo must link to, derived from the package payload so the plan is the
// same whether or not the home has been written yet (a dry run, an init that is
// about to repair the machine).
function planLinks(context: RepoContext, files: Array<RepoFile & { stagingAbs: string }>): RepoPlan {
  const table = loadOwnedTable();
  const homeBase = frameworkHomeOf(context.home);
  const links: Link[] = [];
  const seen = new Set<string>();
  const add = (destRel: string): void => {
    if (seen.has(destRel)) return;
    seen.add(destRel);
    links.push({ destRel, target: path.join(homeBase, ...destRel.split('/')) });
  };
  const seedRels = new Set(SEEDED_FILES.map((seed) => seed.destRel));
  for (const root of table.roots) {
    if (root.base !== 'frameworkHome') continue;
    if (root.id === 'skills') {
      add(root.destRel);
      continue;
    }
    for (const file of files.filter((candidate) => candidate.rootId === root.id)) {
      const top = file.relInRoot.split('/')[0] ?? '';
      if (top !== '' && !seedRels.has(`${root.destRel}/${top}`)) add(`${root.destRel}/${top}`);
    }
  }
  for (const owned of table.files) if (owned.base === 'frameworkHome') add(owned.destRel);
  links.sort((a, b) => a.destRel.localeCompare(b.destRel));

  const seeds = SEEDED_FILES.map((seed): PlannedSeed => {
    const abs = absInProject(context.project, seed.destRel);
    return {
      ...seed,
      sourceAbs: files.find((file) => file.sourcePath === seed.source)?.stagingAbs ?? null,
      present: exists(abs) && !isSymlink(abs),
    };
  });
  const routing = seeds.find((seed) => seed.id === ROUTING_SEED.id);
  const frameworkRouting = routing?.sourceAbs ? readTextIfExists(routing.sourceAbs) : null;
  const skillsRoot = table.roots.find((root) => root.id === 'skills');
  const skillEntries = files
    .filter((file) => file.rootId === 'skills' && skillsRoot !== undefined)
    .map((file) => ({ destRel: `${skillsRoot?.destRel ?? ''}/${file.relInRoot}`, sourceAbs: file.stagingAbs }));
  return {
    links,
    seeds,
    seedText: routing?.present ? readTextIfExists(absInProject(context.project, ROUTING_REL)) : frameworkRouting,
    frameworkRouting,
    skillEntries,
  };
}

export function gitignoreBlock(links: Link[]): string {
  const lines = [BLOCK_START, `${ORCH_REL}/roles/*`, ...SEEDED_FILES.map((seed) => `!${seed.destRel}`)];
  for (const link of links) if (!link.destRel.startsWith(`${ORCH_REL}/roles/`)) lines.push(link.destRel);
  lines.push('.planning/ledger/', BLOCK_END);
  return `${lines.join('\n')}\n`;
}

// Returns the new .gitignore text, or null when the block is already right.
function withGitignoreBlock(existing: string | null, block: string): string | null {
  const text = existing ?? '';
  const start = text.indexOf(BLOCK_START);
  const endAt = start === -1 ? -1 : text.indexOf(BLOCK_END, start);
  let next: string;
  if (start !== -1 && endAt !== -1) {
    next = `${text.slice(0, start)}${block}${text.slice(endAt + BLOCK_END.length).replace(/^\n/, '')}`;
  } else {
    const gap = text === '' || text.endsWith('\n\n') ? '' : text.endsWith('\n') ? '\n' : '\n\n';
    next = `${text}${gap}${block}`;
  }
  return next === text ? null : next;
}

// An older `bm init` copied the framework into the repo and listed what it wrote in
// this deed. Those copies are the tool's own, so linking replaces them; a file the
// deed does not name is the repo's, and stops the run.
function legacyPaths(project: string): Set<string> | null {
  const raw = readJsonIfExists(absInProject(project, LEGACY_RECORD_REL)) as { installedPaths?: unknown } | null;
  if (raw === null || !Array.isArray(raw.installedPaths)) return null;
  return new Set(raw.installedPaths.filter((value): value is string => typeof value === 'string'));
}

function collisionsFor(project: string, link: Link, legacy: Set<string> | null): string | null {
  const abs = absInProject(project, link.destRel);
  const stat = lstatOrNull(abs);
  if (stat === null || stat.isSymbolicLink()) return null;
  if (legacy === null) return link.destRel;
  if (stat.isFile()) return legacy.has(link.destRel) ? null : link.destRel;
  const foreign = walkTree(abs).filter((walked) => walked.kind === 'file' && !legacy.has(`${link.destRel}/${walked.rel}`));
  return foreign.length === 0 ? null : `${link.destRel}/${foreign[0]?.rel ?? ''}`;
}

// A link that this tool made earlier (it points into the home) for a name the
// framework no longer ships.
function staleLinks(project: string, homeBase: string, wanted: Set<string>): string[] {
  const stale: string[] = [];
  const dirs = [ORCH_REL, `${ORCH_REL}/roles`];
  for (const dir of dirs) {
    const abs = absInProject(project, dir);
    if (!exists(abs) || !fs.statSync(abs).isDirectory()) continue;
    for (const name of fs.readdirSync(abs)) {
      const rel = `${dir}/${name}`;
      const stat = lstatOrNull(path.join(abs, name));
      if (stat === null || !stat.isSymbolicLink() || wanted.has(rel)) continue;
      if (path.resolve(fs.readlinkSync(path.join(abs, name))).startsWith(path.resolve(homeBase))) stale.push(rel);
    }
  }
  return stale;
}

function linkMatches(abs: string, target: string): boolean {
  const stat = lstatOrNull(abs);
  return stat !== null && stat.isSymbolicLink() && fs.readlinkSync(abs) === target;
}

function machineLine(current: boolean, sha: string): string {
  return current
    ? `machine: setup matches sha=${sha}`
    : 'machine setup missing or stale';
}

function withPayload<T>(context: RepoContext, body: (files: ReturnType<typeof localPayload>['files'], sha: string) => T): T {
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), 'bm-repo-'));
  try {
    const payload = localPayload(context.frameworkRepo, context.ref, stage);
    return body(payload.files, payload.resolved.shortSha);
  } finally {
    removeTree(stage);
  }
}

// ------------------------------------------------------------------------- init

export function runInit(context: RepoContext): RepoRun {
  const { project, sink } = context;
  checkNodeFloor(process.versions.node, sink);
  requireGit(context.frameworkRepo);
  assertProject(project);

  const state = machineIsCurrent(context.machine);
  sink(`bm init project=${project} sha=${state.sha}`);
  if (!state.current) {
    sink(`${machineLine(false, state.sha)}; ${context.dryRun ? 'would run' : 'running'} update`);
    if (!context.dryRun) {
      const code = runUpdate({ ...context.machine, softness: 'packages' });
      if (code !== 0) return { exitCode: code };
    }
  } else {
    sink(machineLine(true, state.sha));
  }

  return withPayload(context, (files, sha) => {
    const plan = planLinks(context, files);
    const legacy = legacyPaths(project);
    const homeBase = frameworkHomeOf(context.home);

    const collisions = plan.links
      .map((link) => collisionsFor(project, link, legacy))
      .filter((rel): rel is string => rel !== null);
    const duplicates = duplicateSkillNames(project, plan.skillEntries);
    for (const link of plan.links) assertRepoWritable(project, link.destRel);

    for (const link of plan.links) {
      const verb = linkMatches(absInProject(project, link.destRel), link.target) ? 'unchanged' : 'link';
      sink(`${verb}: ${link.destRel} -> ${link.target}`);
    }
    const wanted = new Set(plan.links.map((link) => link.destRel));
    const stale = staleLinks(project, homeBase, wanted);
    for (const rel of stale) sink(`retire: ${rel}`);
    for (const rel of collisions) sink(`collision: ${rel}`);
    for (const seed of plan.seeds) {
      sink(
        seed.sourceAbs === null
          ? `seed ${seed.id}: the framework declares none`
          : seed.present
            ? `seed ${seed.id}: kept, never overwritten: ${seed.destRel}`
            : `seed ${seed.id}: create (seed-only): ${seed.destRel}`,
      );
    }
    for (const duplicate of duplicates) {
      sink(`duplicate skill name ${duplicate.name}: ${duplicate.projectPath} and ${duplicate.frameworkPath} would both load`);
    }

    if (collisions.length > 0 && !context.overwrite) {
      throw new BmError(
        'foreign',
        `${collisions.length} path(s) under ${ORCH_REL} are not links this tool made: ${collisions.join(', ')}; rerun with --overwrite to authorize`,
      );
    }
    if (duplicates.length > 0 && !context.overwrite) {
      throw new BmError(
        'duplicate',
        `skill name collision with ${PROJECT_SKILLS_REL}: ${duplicates.map((duplicate) => duplicate.name).join(', ')}; rerun with --overwrite to authorize`,
      );
    }

    const drift = routingDriftLines(absInProject(project, ROUTING_REL), plan.seedText, declaredRoles(plan.frameworkRouting));
    const gitignoreAbs = absInProject(project, '.gitignore');
    const nextIgnore = withGitignoreBlock(readTextIfExists(gitignoreAbs), gitignoreBlock(plan.links));
    if (nextIgnore !== null) sink('write: .gitignore (managed block)');

    if (context.dryRun) {
      sink('dry-run: wrote nothing');
      return { exitCode: 0 };
    }

    for (const rel of stale) removeTree(absInProject(project, rel));
    for (const link of plan.links) {
      const abs = absInProject(project, link.destRel);
      if (linkMatches(abs, link.target)) continue;
      ensureDir(path.dirname(abs));
      if (lstatOrNull(abs) !== null) removeTree(abs);
      fs.symlinkSync(link.target, abs);
    }
    for (const seed of plan.seeds) {
      if (seed.sourceAbs === null || seed.present) continue;
      assertRepoWritable(project, seed.destRel);
      writeFileAtomic(absInProject(project, seed.destRel), fs.readFileSync(seed.sourceAbs), 0o644);
    }
    if (nextIgnore !== null) writeFileAtomic(gitignoreAbs, nextIgnore, 0o644);
    if (legacy !== null) {
      removeTree(absInProject(project, LEGACY_RECORD_REL));
      sink(`retire: ${LEGACY_RECORD_REL} (links replace the copies it listed)`);
    }

    if (drift.length > 0) {
      for (const line of drift) sink(line);
      sink(`error (drift): ${drift.length} routing structure problem(s); the links were still made`);
      return { exitCode: EXIT_CODES.drift };
    }
    sink(`init: ${plan.links.length} links, sha=${sha} exit=0`);
    return { exitCode: 0 };
  });
}

// ------------------------------------------------------------------------ check

export function runCheck(context: RepoContext): RepoRun {
  const { project, sink } = context;
  checkNodeFloor(process.versions.node, sink);
  requireGit(context.frameworkRepo);
  assertProject(project);

  const state = machineIsCurrent(context.machine);
  sink(`bm check project=${project} sha=${state.sha}`);
  const problems: string[] = [];
  if (!state.current) problems.push(`${machineLine(false, state.sha)}; run bm update`);

  withPayload(context, (files) => {
    const plan = planLinks(context, files);
    for (const link of plan.links) {
      const abs = absInProject(project, link.destRel);
      const stat = lstatOrNull(abs);
      if (stat === null) problems.push(`missing link: ${link.destRel}`);
      else if (!linkMatches(abs, link.target)) problems.push(`wrong link: ${link.destRel} is not a link to ${link.target}`);
    }
    for (const seed of plan.seeds) if (!seed.present) problems.push(`missing: ${seed.destRel}`);
    if (exists(absInProject(project, ROUTING_REL))) problems.push(...routingDriftLines(absInProject(project, ROUTING_REL), plan.seedText, declaredRoles(plan.frameworkRouting)));
    const ignored = withGitignoreBlock(readTextIfExists(absInProject(project, '.gitignore')), gitignoreBlock(plan.links));
    if (ignored !== null) problems.push('missing: .gitignore managed block');
    if (legacyPaths(project) !== null) problems.push(`legacy: ${LEGACY_RECORD_REL} is left from an older init; run bm init`);
  });

  for (const line of problems) sink(line);
  if (problems.length > 0) {
    sink(`check: fail — ${problems.length} problem(s); run bm init; exit=4`);
    return { exitCode: EXIT_CODES.drift };
  }
  sink('check: pass — this repository points at the machine setup; exit=0');
  return { exitCode: 0 };
}
