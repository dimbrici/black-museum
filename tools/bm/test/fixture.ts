// Shared offline fixtures for the bm installer tests.
//
// Everything is local: a bare repository built from FIXTURE_TREE in a temporary
// directory, a throw-away home, a throw-away consumer project, and a subprocess
// wrapper for the CLI. No network, no writes outside os.tmpdir(), no dependency
// on the real $HOME or on this repository's own content.

import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';

export const REPO_ROOT = path.resolve(import.meta.dirname, '..', '..', '..');
// False in a copy made with `git archive`, where the CLI is right not to call itself a checkout.
export const NEEDS_CHECKOUT = fs.existsSync(path.join(REPO_ROOT, '.git')) ? false : 'needs a git checkout; this is a bare copy';
export const CLI_PATH = path.join(REPO_ROOT, 'tools', 'bm', 'cli.ts');

// The fixture repository mirrors the shape the owned-path table cares about:
// roles plus the seed routing file, recursive skills (a skill with a nested
// templates directory), owned helper files, two extensions, and the excluded
// docs/ and README.md.
export type FixtureFile = { content: string; mode?: number };

export const FIXTURE_TREE: Record<string, FixtureFile> = {
  'framework/roles/orchestrator.md': { content: '# orchestrator\n' },
  'framework/roles/executor.md': { content: '# executor\n' },
  // A real `role -> mapping` document: R7 judges the seed structurally, so the
  // fixture's routing file must be one a repository would accept.
  'framework/roles/models.yaml': {
    content:
      'planning:\n  provider: fixture\n  model: fixture-models\nimplementation:\n  provider: fixture\n  model: fixture-model-i\n',
  },
  'framework/skills/brainstorming/SKILL.md': { content: '# brainstorming\n' },
  'framework/skills/make-plan/SKILL.md': { content: '# make plan\n' },
  'framework/skills/make-plan/templates/task.md': { content: '# task template\n' },
  'framework/helpers/start-agent.sh': { content: '#!/bin/sh\necho start\n', mode: 0o755 },
  'framework/helpers/routing_lookup.py': { content: 'print("route")\n' },
  'framework/helpers/resolve_skills.py': { content: 'print("skills")\n' },
  'framework/helpers/package_file.py': { content: 'print("package")\n' },
  'framework/helpers/check_report.py': { content: 'print("check")\n' },
  'framework/helpers/check_family.py': { content: 'print("family")\n' },
  'framework/helpers/review_snapshot.py': { content: 'print("snapshot")\n' },
  'framework/helpers/merge_package.py': { content: 'print("merge")\n' },
  'framework/helpers/build_brief.py': { content: 'print("brief")\n' },
  'framework/helpers/choose_route.py': { content: 'print("route")\n' },
  'framework/helpers/risk_answers.py': { content: 'print("risk")\n' },
  'framework/helpers/checks_record.py': { content: 'print("record")\n' },
  'framework/helpers/record_review.py': { content: 'print("review")\n' },
  'framework/helpers/review_cases.py': { content: 'print("cases")\n' },
  'framework/helpers/open_package.py': { content: 'print("open")\n' },
  'framework/helpers/own_work.py': { content: 'print("own")\n' },
  'framework/helpers/prepare_worktree.py': { content: 'print("worktree")\n' },
  'framework/helpers/check_plan.py': { content: 'print("plan")\n' },
  'framework/roles/checks.yaml': { content: 'checks:\n  - use: owned\n    then: refuse\n' },
  'framework/helpers/change_checks.py': { content: 'print("changes")\n' },
  'framework/helpers/check_baseline.py': { content: 'print("baseline")\n' },
  'framework/helpers/check_metrics.py': { content: 'print("metrics")\n' },
  'framework/helpers/check_spec_refs.py': { content: 'print("spec refs")\n' },
  'framework/helpers/relay-lib.sh': { content: '#!/bin/sh\nrelay() { :; }\n', mode: 0o755 },
  'framework/helpers/relay-template.sh': { content: '#!/bin/sh\ntemplate() { :; }\n', mode: 0o755 },
  'README.md': { content: '# readme\n' },
  'docs/guide.md': { content: '# guide\n' },
  'pi-extensions/alpha/index.ts': { content: 'export const alpha = 1;\n' },
  'pi-extensions/beta/index.ts': { content: 'export const beta = 1;\n' },
};

// Files that must never be selected into the payload at all.
export const EXCLUDED_FROM_PAYLOAD = [
  'README.md',
  'docs/guide.md',
];

export const SEED_SOURCE = 'framework/roles/models.yaml';

// The exact seed bytes the fixture ships, so tests assert against the payload
// instead of retyping it (R7 judges this document structurally).
export const SEED_CONTENT = FIXTURE_TREE[SEED_SOURCE].content;

// Produced markdown in the six protected record paths, written into a consumer
// space before an install so survival can be hashed.
export const PRODUCED_FILES: Record<string, string> = {
  '.planning/ledger/LEDGER.md': '# ledger\nproduced line\n',
  '.planning/specs/SPEC.md': '# spec\nproduced line\n',
  '.planning/decisions/DECISION.md': '# decision\nproduced line\n',
  '.planning/docs/DOC.md': '# doc\nproduced line\n',
  '.planning/workflow/WORKFLOW.md': '# workflow\nproduced line\n',
  '.planning/orch/handoffs/HANDOFF.md': '# handoff\nproduced line\n',
};

export type Fixture = { root: string; bare: string; work: string; sha: string };

const GIT_ENV: Record<string, string> = {
  ...(process.env as Record<string, string>),
  GIT_CONFIG_GLOBAL: '/dev/null',
  GIT_CONFIG_SYSTEM: '/dev/null',
  GIT_AUTHOR_NAME: 'bm test',
  GIT_AUTHOR_EMAIL: 'bm-test@example.com',
  GIT_COMMITTER_NAME: 'bm test',
  GIT_COMMITTER_EMAIL: 'bm-test@example.com',
  GIT_TERMINAL_PROMPT: '0',
};

export function tempDir(label: string): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), `bm-test-${label}-`));
}

export function cleanup(target: string): void {
  fs.rmSync(target, { recursive: true, force: true });
}

export function git(args: string[], cwd: string): string {
  const result = spawnSync('git', args, { cwd, env: GIT_ENV, encoding: 'utf8' });
  if (result.status !== 0) {
    throw new Error(`git ${args.join(' ')} failed (${String(result.status)}): ${result.stderr}`);
  }
  return result.stdout;
}

function writeTree(root: string, tree: Record<string, FixtureFile>): void {
  for (const [rel, file] of Object.entries(tree)) {
    const abs = path.join(root, rel);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, file.content, { mode: file.mode ?? 0o644 });
    fs.chmodSync(abs, file.mode ?? 0o644);
  }
}

// A local bare repository plus the working clone that pushed to it.
export function makeRemote(root: string = tempDir('remote')): Fixture {
  const bare = path.join(root, 'remote.git');
  const work = path.join(root, 'work');
  fs.mkdirSync(bare, { recursive: true });
  fs.mkdirSync(work, { recursive: true });
  git(['init', '--quiet', '--initial-branch=main', '--bare', bare], root);
  git(['init', '--quiet', '--initial-branch=main'], work);
  writeTree(work, FIXTURE_TREE);
  git(['add', '--all'], work);
  git(['commit', '--quiet', '-m', 'fixture payload'], work);
  git(['remote', 'add', 'origin', bare], work);
  git(['push', '--quiet', 'origin', 'HEAD:refs/heads/main'], work);
  const sha = git(['rev-parse', 'HEAD'], work).trim();
  return { root, bare, work, sha };
}

// One extra commit on `main`, returning the new sha. Used for stale-record tests.
export function commitChange(fx: Fixture, rel: string, content: string): string {
  const abs = path.join(fx.work, rel);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, content);
  git(['add', '--all'], fx.work);
  git(['commit', '--quiet', '-m', `change ${rel}`], fx.work);
  git(['push', '--quiet', 'origin', 'HEAD:refs/heads/main'], fx.work);
  return git(['rev-parse', 'HEAD'], fx.work).trim();
}

// A stand-in for `pi`, beside the home so that no tree the installer owns (or that a
// test hashes) sees it. It logs its arguments and the home it was pointed at, and
// reaches no network. PI_STUB_EXIT makes it fail.
const PI_STUB = `#!/bin/sh
dir=$(dirname "$0")
echo "$*" >> "$dir/pi-calls"
echo "$HOME $PI_CODING_AGENT_DIR" > "$dir/pi-env"
if [ -n "$PI_STUB_EXIT" ]; then echo "stub says no" >&2; exit "$PI_STUB_EXIT"; fi
`;

export function stubBin(home: string): string {
  return path.join(path.dirname(home), 'stub-bin');
}

export function makeHome(root: string): string {
  const home = path.join(root, 'home');
  fs.mkdirSync(path.join(home, '.local', 'bin'), { recursive: true });
  fs.mkdirSync(stubBin(home), { recursive: true });
  fs.writeFileSync(path.join(stubBin(home), 'pi'), PI_STUB, { mode: 0o755 });
  return home;
}

export function piCalls(home: string): string[] {
  const log = path.join(stubBin(home), 'pi-calls');
  return fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim().split('\n') : [];
}

export function makeProject(root: string): string {
  const project = path.join(root, 'project');
  fs.mkdirSync(project, { recursive: true });
  return project;
}

// Writes PRODUCED_FILES under <base>/.planning, as a consumer space would have them.
export function seedProduced(base: string): string[] {
  const written: string[] = [];
  for (const [rel, content] of Object.entries(PRODUCED_FILES)) {
    const abs = path.join(base, rel);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, content);
    written.push(abs);
  }
  return written;
}

function exeBits(mode: number): string {
  return (mode & 0o111) === 0 ? '-' : 'x';
}

// Independent of the tool's own snapshot helpers on purpose: a test that uses the
// code under test to compare trees can agree with its own bug.
export function hashTree(target: string): Map<string, string> {
  const out = new Map<string, string>();
  if (!fs.existsSync(target)) return out;
  const visit = (dir: string) => {
    for (const name of fs.readdirSync(dir).sort()) {
      const abs = path.join(dir, name);
      const rel = path.relative(target, abs).split(path.sep).join('/');
      const st = fs.lstatSync(abs);
      if (st.isSymbolicLink()) {
        out.set(rel, `symlink:${fs.readlinkSync(abs)}`);
      } else if (st.isDirectory()) {
        out.set(`${rel}/`, 'dir');
        visit(abs);
      } else {
        out.set(rel, createHash('sha256').update(fs.readFileSync(abs)).digest('hex') + exeBits(st.mode));
      }
    }
  };
  visit(target);
  return out;
}

export function diffHashes(
  before: Map<string, string>,
  after: Map<string, string>,
): string[] {
  const rels = [...new Set([...before.keys(), ...after.keys()])].sort();
  const diffs: string[] = [];
  for (const rel of rels) {
    const a = before.get(rel);
    const b = after.get(rel);
    if (a === b) continue;
    if (a === undefined) diffs.push(`added ${rel}`);
    else if (b === undefined) diffs.push(`removed ${rel}`);
    else diffs.push(`changed ${rel}`);
  }
  return diffs;
}

export function findOnPath(name: string): string | null {
  for (const dir of (process.env.PATH ?? '').split(path.delimiter)) {
    if (dir === '') continue;
    const candidate = path.join(dir, name);
    try {
      fs.accessSync(candidate, fs.constants.X_OK);
      return path.dirname(candidate);
    } catch {
      // keep looking
    }
  }
  return null;
}

// A PATH that satisfies the tool's fixed prerequisites (git, node, and the
// resolved home's .local/bin) without touching the real one.
export function fullPath(home: string): string {
  return [
    // First, so a real pi installed beside node is never the one that runs.
    stubBin(home),
    path.dirname(process.execPath),
    findOnPath('git') ?? '',
    path.join(home, '.local', 'bin'),
    '/usr/bin',
    '/bin',
  ]
    .filter((entry) => entry !== '')
    .join(path.delimiter);
}

export type RunOutput = { code: number; stdout: string; stderr: string };

export function runCli(
  args: string[],
  env: Record<string, string>,
  cwd: string = REPO_ROOT,
): RunOutput {
  const result = spawnSync(process.execPath, [CLI_PATH, ...args], { env, cwd, encoding: 'utf8' });
  return {
    code: result.status ?? -1,
    stdout: result.stdout ?? '',
    stderr: result.stderr ?? '',
  };
}

// Env for a CLI run: PATH is the only thing a caller normally changes.
export function cliEnv(home: string, overrides: Record<string, string> = {}): Record<string, string> {
  return {
    HOME: home,
    PATH: fullPath(home),
    TMPDIR: os.tmpdir(),
    GIT_CONFIG_GLOBAL: '/dev/null',
    GIT_CONFIG_SYSTEM: '/dev/null',
    GIT_TERMINAL_PROMPT: '0',
    ...overrides,
  };
}

export function installArgs(
  fx: Fixture,
  home: string,
  project: string,
  extra: string[] = [],
): string[] {
  return ['update', '--remote', fx.bare, '--ref', 'main', '--home', home, '--project', project, ...extra];
}

// ---------------------------------------------------------------- repo mode

// Repo mode reads a local framework checkout at a ref, so the fixture is a normal
// (non-bare) repository whose working tree the tests commit to. Commits are made
// through this helper so every fixture commit has an identity without touching a
// developer's git config.
export type FrameworkRepo = {
  root: string;
  repo: string;
  commit: (message: string) => string;
  sha: () => string;
};

export function makeFrameworkRepo(root: string = tempDir('framework-repo')): FrameworkRepo {
  const repo = path.join(root, 'framework-checkout');
  fs.mkdirSync(repo, { recursive: true });
  writeTree(repo, FIXTURE_TREE);
  git(['init', '--quiet', '--initial-branch=main'], repo);
  const commit = (message: string): string => {
    git(['add', '--all'], repo);
    git(['commit', '--quiet', '-m', message], repo);
    return git(['rev-parse', 'HEAD'], repo).trim();
  };
  const sha = (): string => git(['rev-parse', 'HEAD'], repo).trim();
  commit('fixture payload');
  return { root, repo, commit, sha };
}

// Writes or overwrites one file inside a framework checkout's working tree. The
// caller commits afterwards, so the payload a verb sees is a committed tree.
export function writeFrameworkFile(repo: string, rel: string, content: string, mode = 0o644): void {
  const abs = path.join(repo, rel);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, content, { mode });
  fs.chmodSync(abs, mode);
}

export function removeFrameworkFile(repo: string, rel: string): void {
  fs.rmSync(path.join(repo, rel), { force: true });
}

// The repo-mode verbs: no remote, no machine home, no identity. `--project` and
// `--framework` are explicit so a test never depends on the working directory or
// on the checkout the CLI happens to live in.
export function repoArgs(
  verb: 'init' | 'check',
  project: string,
  frameworkRepo: string,
  extra: string[] = [],
): string[] {
  return [verb, '--project', project, '--framework', frameworkRepo, ...extra];
}

export function makeRepoProject(root: string = tempDir('repo-project')): string {
  const project = path.join(root, 'consumer');
  fs.mkdirSync(project, { recursive: true });
  return project;
}

export const INIT_RECORD = '.planning/orch/init-record.json';
export const ROUTING_FILE = '.planning/orch/roles/models.yaml';

// The framework-owned set the fixture payload installs, as the R10 table states it
// (the routing seed and the record are asserted separately because both are
// special-cased).
export const EXPECTED_INSTALLED = [
  '.planning/orch/roles/build_brief.py',
  '.planning/orch/roles/change_checks.py',
  '.planning/orch/roles/check_baseline.py',
  '.planning/orch/roles/check_family.py',
  '.planning/orch/roles/check_metrics.py',
  '.planning/orch/roles/check_plan.py',
  '.planning/orch/roles/check_report.py',
  '.planning/orch/roles/check_spec_refs.py',
  '.planning/orch/roles/checks_record.py',
  '.planning/orch/roles/choose_route.py',
  '.planning/orch/roles/risk_answers.py',
  '.planning/orch/roles/executor.md',
  '.planning/orch/roles/merge_package.py',
  '.planning/orch/roles/open_package.py',
  '.planning/orch/roles/own_work.py',
  '.planning/orch/roles/orchestrator.md',
  '.planning/orch/roles/record_review.py',
  '.planning/orch/roles/review_cases.py',
  '.planning/orch/roles/package_file.py',
  '.planning/orch/roles/prepare_worktree.py',
  '.planning/orch/roles/resolve_skills.py',
  '.planning/orch/roles/review_snapshot.py',
  '.planning/orch/roles/routing_lookup.py',
  '.planning/orch/roles/start-agent.sh',
  '.planning/orch/relay-lib.sh',
  '.planning/orch/relay-template.sh',
  '.planning/orch/skills/brainstorming/SKILL.md',
  '.planning/orch/skills/make-plan/SKILL.md',
  '.planning/orch/skills/make-plan/templates/task.md',
];

// Installed files that arrive with the executable bit, as the source tree declares
// it for `framework/helpers/start-agent.sh` and the owned relay helpers.
export const EXECUTABLE_INSTALLED = [
  '.planning/orch/roles/start-agent.sh',
  '.planning/orch/relay-lib.sh',
  '.planning/orch/relay-template.sh',
];

export function readInitRecordFile(project: string): Record<string, unknown> {
  return JSON.parse(fs.readFileSync(path.join(project, INIT_RECORD), 'utf8')) as Record<string, unknown>;
}

export function isExecutableFile(abs: string): boolean {
  return (fs.lstatSync(abs).mode & 0o111) !== 0;
}
