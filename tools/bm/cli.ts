// bm — install the machine-home payload from a git remote, and install, check
// or preview the framework payload inside one consumer repository.
//
// Direct invocation works from a checkout (`node tools/bm/cli.ts <verb>`). The
// released form is the `@dimbrici/bm` package tarball attached to each GitHub
// Release (`npm i -g <release asset url>`), whose `bm` bin is `tools/bm/bin.ts`,
// bundled to `dist/bm.js`.
//
// Every machine-home run prints the resolved short sha, including runs that fail.
// When the ref cannot be resolved at all, it prints `sha=unresolved` and says why.

import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { apply, writeInstallRecord } from './apply.ts';
import {
  CHECK_IDENTITIES,
  checkPrerequisites,
  expectedFromPayload,
  inspectHome,
  readInstallRecord,
  type CheckIdentity,
} from './inspect.ts';
import { checkFlags, installPackages, readPiPackages, type PiPackage } from './packages.ts';
import { formatCheck, planApply, listLimit } from './plan.ts';
import {
  INSTALLED_FRAMEWORK_MARKER,
  readInstalledShortSha,
  repoExitCode,
  runCheck,
  runDiff,
  runInit,
  type RepoContext,
} from './repo.ts';
import { materialize, resolveRef, shortShaOf } from './source.ts';
import { parseTargetVersion, runUpgrade, type ReleaseVersion } from './upgrade.ts';
import {
  EXIT_CODES,
  BmError,
  exitCodeFor,
  isEntryPoint,
  removeTree,
  run,
  type ErrorKind,
} from './util.ts';

export const PACKAGE_NAME = '@dimbrici/bm';

// Walks up from `start` to the nearest package.json naming this package. In a
// checkout that is the repository root; when bundled, it is the package directory.
export function packageRoot(start: string = import.meta.dirname): string {
  let dir = path.resolve(start);
  for (;;) {
    const file = path.join(dir, 'package.json');
    if (fs.existsSync(file)) {
      try {
        const parsed = JSON.parse(fs.readFileSync(file, 'utf8')) as { name?: unknown };
        if (parsed.name === PACKAGE_NAME) return dir;
      } catch {
        // Unreadable or unparsable package.json: keep walking.
      }
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  throw new BmError('internal', `cannot find the ${PACKAGE_NAME} package.json above ${start}`);
}

type PackageJson = { version?: string; repository?: string | { url?: string } };

function readPackageJson(root: string): PackageJson {
  return JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8')) as PackageJson;
}

function piPackages(): PiPackage[] {
  return readPiPackages(readPackageJson(packageRoot()));
}

export function defaultFramework(env: NodeJS.ProcessEnv = process.env): string {
  const fromEnv = env.BM_FRAMEWORK;
  if (fromEnv !== undefined && fromEnv !== '') return fromEnv;
  return packageRoot();
}

// `install` and machine-home `check` reach a git remote; `init`, repo `check` and
// `diff` work on one consumer repository from a local framework checkout;
// `upgrade` updates a globally installed `@dimbrici/bm` CLI in place.
type Verbs = 'install' | 'check' | 'init' | 'diff' | 'upgrade';

type Options = {
  verb: Verbs;
  remote: string;
  remoteOrigin: string | null;
  ref: string;
  home: string;
  project: string;
  frameworkRepo: string;
  identity: CheckIdentity;
  allowExtensionsRoot: boolean;
  withPackages: string[];
  withoutPackages: string[];
  keepOldCopies: boolean;
  dryRun: boolean;
  overwrite: boolean;
  to: ReleaseVersion | null;
  force: boolean;
  fault: string | null;
  help: boolean;
  version: boolean;
};

export function usage(): string[] {
  return [
    'bm — install and check the orch framework payload from a git remote',
    '',
    'usage:',
    '  bm install --identity <recorded|current-ref> [options]',
    '  bm check   --identity <recorded|current-ref> [options]',
    '  bm init    [--project <dir>] [--framework <checkout>] [--ref <ref>]',
    '               [--dry-run] [--overwrite]',
    '  bm check   [--project <dir>] [--framework <checkout>]   repo mode',
    '  bm diff    [--project <dir>] [--framework <checkout>] [--ref <ref>]   repo mode',
    '  bm upgrade [--to <version>] [--dry-run] [--force]',
    '  bm --help',
    '  bm --version',
    '',
    'Without --identity, `check` inspects the consumer repository against its own',
    'init-record.json and needs no remote. With --identity it is machine-home mode.',
    '',
    'options:',
    '  --identity <mode>       comparison identity. Required: Gate 2 (recorded sha',
    '                          versus current ref) is open, so this tool does not',
    '                          choose for you. `recorded` compares against the last',
    '                          install record and warns when the ref is newer;',
    '                          `current-ref` compares against the ref as fetched now.',
    '  --remote <path|url>     payload remote (default: origin URL of this repository)',
    '  --ref <ref>             ref to resolve (default: main)',
    '  --home <dir>            target home (default: $HOME)',
    '  --project <dir>         consumer project (default: cwd). Machine-home verbs use',
    '                          it for duplicate detection; repo verbs install into it.',
    '  --framework <dir>       local framework checkout repo verbs read (default: the',
    '                          checkout this CLI runs from). Repo verbs never use a',
    '                          network remote.',
    '  --dry-run               init, diff, upgrade: print the plan and write nothing',
    '  --overwrite             repo verbs: allow overwriting colliding files. The',
    '                          routing file stays seed-only even with this flag.',
    '  --to <version>          upgrade: install a specific release version (e.g. 0.2.0 or v0.2.0)',
    '  --force                 upgrade: reinstall even if already on the target version',
    '  --allow-extensions-root write the gated extensions root (Gate 1, QP-009 / T248).',
    '                          Without this the root is inspected and deferred;',
    '                          install never touches it and check still reports its drift.',
    '  --with <package>        install: add an optional pi package (repeatable)',
    '  --without <package>     install: remove it (repeatable). Both are remembered',
    '                          and need --allow-extensions-root.',
    '  --keep-old             keep the .old copies left by a replaced root',
    '  --fault <point>        test only: after-resolve | before-checkout | after-root:<id>',
    '',
    'exit codes:',
    ...Object.entries(EXIT_CODES).map(([kind, code]) => `  ${String(code).padStart(2)}  ${kind}`),
  ];
}

// One predicate for both the parse gate and the dispatch, so the two cannot drift.
// The verb split (R4). `init` and `diff` are repo verbs outright. `check` is one
// verb with two targets, told apart by `--identity`: machine-home `check` requires it
// (Gate 2 is open, so this tool does not choose an identity), repo `check` takes it
// never. One mode, one meaning — never an overloaded flag.
function isRepoMode(options: Options): boolean {
  if (options.verb === 'init' || options.verb === 'diff') return true;
  return options.verb === 'check' && options.identity === null;
}

function takeValue(args: string[], index: number, flag: string): string {
  const value = args[index + 1];
  if (value === undefined || value.startsWith('--')) {
    throw new BmError('usage', `${flag} needs a value`);
  }
  return value;
}

function defaultOptions(verb: Verbs, overrides: Partial<Options> = {}): Options {
  return {
    verb,
    remote: '',
    remoteOrigin: null,
    ref: 'main',
    home: os.homedir(),
    project: process.cwd(),
    frameworkRepo: '',
    identity: null as unknown as CheckIdentity,
    allowExtensionsRoot: false,
    withPackages: [],
    withoutPackages: [],
    keepOldCopies: false,
    dryRun: false,
    overwrite: false,
    to: null,
    force: false,
    fault: null,
    help: false,
    version: false,
    ...overrides,
  };
}

function parseUpgradeArgs(args: string[]): Options {
  const options = defaultOptions('upgrade');
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    switch (arg) {
      case '--to':
        options.to = parseTargetVersion(takeValue(args, i, arg));
        i += 1;
        break;
      case '--dry-run':
        options.dryRun = true;
        break;
      case '--force':
        options.force = true;
        break;
      case '--help':
      case '-h':
        options.help = true;
        break;
      default:
        throw new BmError('usage', `unknown option ${JSON.stringify(arg)} for upgrade`);
    }
  }
  return options;
}

function checkPackageFlags(options: Options): void {
  if (options.withPackages.length + options.withoutPackages.length === 0) return;
  if (options.verb !== 'install') throw new BmError('usage', '--with and --without belong to install');
  if (!options.allowExtensionsRoot) {
    throw new BmError('usage', '--with and --without need --allow-extensions-root: a package is code pi runs');
  }
  checkFlags(piPackages(), { with: options.withPackages, without: options.withoutPackages });
}

export function parseArgs(argv: string[]): Options {
  if (argv.length === 0) throw new BmError('usage', 'no verb given');
  const first = argv[0];
  if (first === '--help' || first === '-h' || first === 'help' || first === '--version' || first === '-V') {
    // Help and version never read the framework, so they must not resolve it:
    // a missing package.json here must not make them throw.
    return defaultOptions('check', {
      identity: 'current-ref',
      help: true,
      version: first === '--version' || first === '-V',
    });
  }
  if (first === 'upgrade') return parseUpgradeArgs(argv.slice(1));
  if (first !== 'install' && first !== 'check' && first !== 'init' && first !== 'diff') {
    throw new BmError(
      'usage',
      `unknown verb ${JSON.stringify(first)}; expected install, check, init, diff or upgrade`,
    );
  }

  const options = defaultOptions(first, { frameworkRepo: defaultFramework() });

  for (let i = 1; i < argv.length; i += 1) {
    const arg = argv[i];
    switch (arg) {
      case '--remote':
        options.remote = takeValue(argv, i, arg);
        i += 1;
        break;
      case '--ref':
        options.ref = takeValue(argv, i, arg);
        i += 1;
        break;
      case '--home':
        options.home = takeValue(argv, i, arg);
        i += 1;
        break;
      case '--project':
        options.project = takeValue(argv, i, arg);
        i += 1;
        break;
      case '--framework':
        options.frameworkRepo = takeValue(argv, i, arg);
        i += 1;
        break;
      case '--dry-run':
        options.dryRun = true;
        break;
      case '--overwrite':
        options.overwrite = true;
        break;
      case '--identity': {
        const value = takeValue(argv, i, arg);
        if (!CHECK_IDENTITIES.includes(value as CheckIdentity)) {
          throw new BmError(
            'usage',
            `unknown identity ${JSON.stringify(value)}; expected one of ${CHECK_IDENTITIES.join(', ')}`,
          );
        }
        options.identity = value as CheckIdentity;
        i += 1;
        break;
      }
      case '--allow-extensions-root':
        options.allowExtensionsRoot = true;
        break;
      case '--with':
        options.withPackages.push(takeValue(argv, i, arg));
        i += 1;
        break;
      case '--without':
        options.withoutPackages.push(takeValue(argv, i, arg));
        i += 1;
        break;
      case '--keep-old':
        options.keepOldCopies = true;
        break;
      case '--fault':
        options.fault = takeValue(argv, i, arg);
        i += 1;
        break;
      case '--help':
      case '-h':
        options.help = true;
        break;
      default:
        throw new BmError('usage', `unknown option ${JSON.stringify(arg)}`);
    }
  }

  if (options.help) return options;
  checkPackageFlags(options);
  if (isRepoMode(options)) {
    // Repo mode: one consumer repository, no remote, no machine home.
    if (options.remote !== '') {
      throw new BmError(
        'usage',
        `${options.verb} reads the local framework checkout given by --framework; --remote belongs to install and machine-home check`,
      );
    }
    return options;
  }
  // Repo-only flags on a machine-home verb are a usage error, never silently ignored.
  for (const flag of [options.dryRun ? '--dry-run' : '', options.overwrite ? '--overwrite' : '']) {
    if (flag !== '') {
      throw new BmError(
        'usage',
        `${flag} applies to repo verbs (init, diff, repo check); ${options.verb} has no preview and no overwrite`,
      );
    }
  }
  if (options.identity === null) {
    throw new BmError(
      'usage',
      '--identity is required: Gate 2 (recorded sha versus current ref) is open and this tool does not choose',
    );
  }
  if (options.remote === '') {
    const found = defaultRemote();
    if (found === null) {
      throw new BmError(
        'usage',
        `no --remote given and ${packageRoot()} has no origin remote or package.json repository to read the payload from`,
      );
    }
    options.remote = found.url;
    options.remoteOrigin = found.source;
  }
  return options;
}

function isGitCheckout(dir: string): boolean {
  return fs.existsSync(path.join(dir, '.git'));
}

// The payload remote for machine-home verbs: the origin of a git checkout of this
// package, else the package.json `repository` field. A git checkout without an
// origin has no remote at all; the package.json fallback is for the installed
// package only, so it never applies to a checkout.
export function defaultRemote(root: string = packageRoot()): { url: string; source: string } | null {
  if (isGitCheckout(root)) {
    try {
      const result = run('git', ['-C', root, 'remote', 'get-url', 'origin']);
      const url = result.code === 0 ? result.stdout.trim() : '';
      if (url !== '') return { url, source: `origin of ${root}` };
    } catch {
      // No usable origin.
    }
    return null;
  }
  const repository = readPackageJson(root).repository;
  const raw = typeof repository === 'string' ? repository : repository?.url;
  const url = (raw ?? '').trim().replace(/^git\+/, '');
  return url === '' ? null : { url, source: `repository of ${PACKAGE_NAME} ${root}` };
}

// `bm --version`: the package version and the short sha of the framework it
// carries. Never throws; any failure falls back to `unknown`.
export function versionString(): string {
  try {
    const root = packageRoot();
    const version = readPackageJson(root).version ?? '0.0.0';
    let sha = 'unknown';
    try {
      const installedSha = readInstalledShortSha(root);
      if (installedSha !== null) {
        sha = installedSha;
      } else if (!fs.existsSync(path.join(root, INSTALLED_FRAMEWORK_MARKER)) && isGitCheckout(root)) {
        const result = run('git', ['-C', root, 'rev-parse', 'HEAD']);
        if (result.code === 0 && result.stdout.trim() !== '') sha = shortShaOf(result.stdout.trim());
      }
    } catch {
      sha = 'unknown';
    }
    return `${version} (${sha})`;
  } catch {
    return 'unknown';
  }
}

function print(lines: string[]): void {
  for (const line of lines) process.stdout.write(`${line}\n`);
}

function describeRepositories(options: Options): string[] {
  const origin = options.remoteOrigin === null ? '' : ` (${options.remoteOrigin})`;
  return [`bm ${options.verb} identity=${options.identity}`, `remote=${options.remote}${origin}`, `ref=${options.ref}`];
}

function repoContext(options: Options): RepoContext {
  return {
    project: path.resolve(options.project),
    frameworkRepo: path.resolve(options.frameworkRepo),
    ref: options.ref,
    dryRun: options.dryRun,
    overwrite: options.overwrite,
    now: () => new Date(),
    sink: (line) => process.stdout.write(`${line}\n`),
  };
}

function reportError(error: unknown): ErrorKind {
  const kind: ErrorKind = error instanceof BmError ? error.kind : 'internal';
  const message = error instanceof Error ? error.message : String(error);
  print([`error (${kind}): ${message}`]);
  return kind;
}

// Repo mode runs before any machine-home prerequisite: it needs git and node, but
// never a launcher directory or a remote (§R4, R9).
function runRepoVerb(options: Options): number {
  try {
    const context = repoContext(options);
    if (options.verb === 'init') return runInit(context).exitCode;
    if (options.verb === 'diff') return runDiff(context).exitCode;
    return runCheck(context).exitCode;
  } catch (error) {
    reportError(error);
    return repoExitCode(error);
  }
}

async function runUpgradeVerb(options: Options): Promise<number> {
  try {
    const result = await runUpgrade({
      packageRoot: packageRoot(),
      packageName: PACKAGE_NAME,
      target: options.to === null ? { kind: 'latest' } : { kind: 'tag', release: options.to },
      dryRun: options.dryRun,
      force: options.force,
      sink: (line) => process.stdout.write(`${line}\n`),
    });
    return result.exitCode;
  } catch (error) {
    return exitCodeFor(reportError(error));
  }
}

// Runs after the framework files are in place, so a failure here leaves a
// consistent home and a rerun only repeats the packages.
function runPackages(options: Options): void {
  installPackages({
    packages: piPackages(),
    flags: { with: options.withPackages, without: options.withoutPackages },
    home: options.home,
    project: options.project,
    authorised: options.allowExtensionsRoot,
    sink: (line) => print([line]),
  });
}

function stagingDir(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'bm-stage-'));
}

export async function main(argv: string[]): Promise<number> {
  let options: Options;
  try {
    options = parseArgs(argv);
  } catch (error) {
    if (error instanceof BmError) {
      print([`bm: ${error.message}`, 'sha=unresolved', '', ...usage()]);
      return exitCodeFor(error.kind);
    }
    print([`bm: ${error instanceof Error ? error.message : String(error)}`, 'sha=unresolved']);
    return EXIT_CODES.internal;
  }

  if (options.version) {
    print([versionString()]);
    return 0;
  }

  if (options.help) {
    print(usage());
    return 0;
  }

  if (options.verb === 'upgrade') return runUpgradeVerb(options);

  // Repo mode: `init`/`diff` always; `check` when no --identity was given, which
  // is what makes repo `check` and machine-home `check` two distinguishable runs.
  if (isRepoMode(options)) return runRepoVerb(options);

  const prerequisites = checkPrerequisites(options.home, process.env);
  if (prerequisites.missing.length > 0) {
    // Without git the ref cannot be resolved, so there is no short sha to print.
    print([
      ...describeRepositories(options),
      'sha=unresolved',
      ...prerequisites.missing.map((item) => `prerequisite missing: ${item}`),
    ]);
    return EXIT_CODES.prerequisite;
  }

  let resolved;
  try {
    resolved = resolveRef(options.remote, options.ref);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    const kind = error instanceof BmError ? error.kind : 'internal';
    print([...describeRepositories(options), 'sha=unresolved', `error (${kind}): ${message}`]);
    return exitCodeFor(kind);
  }

  print([
    ...describeRepositories(options),
    `sha=${resolved.shortSha} (${resolved.sha})`,
    `home=${path.resolve(options.home)}`,
    `project=${path.resolve(options.project)}`,
  ]);

  if (options.fault === 'after-resolve') {
    print([
      `error (fetch): fault injection: aborting after ${resolved.shortSha} resolved, before any fetch or write`,
    ]);
    return EXIT_CODES.fetch;
  }

  const stage = stagingDir();
  try {
    let payloadSha = resolved.sha;
    let stale: { recordedSha: string; currentSha: string } | null = null;
    if (options.identity === 'recorded') {
      const record = readInstallRecord(options.home);
      if (record.sha !== null && record.sha !== resolved.sha) {
        stale = { recordedSha: record.sha, currentSha: resolved.sha };
        payloadSha = record.sha;
      }
    }

    const target =
      payloadSha === resolved.sha
        ? resolved
        : { ...resolveRef(options.remote, payloadSha), ref: payloadSha };

    const payload = materialize(target, stage, {
      faultBeforeCheckout: options.fault === 'before-checkout',
    });

    const expected = expectedFromPayload(payload, {
      home: options.home,
      project: options.project,
      identity: options.identity,
    });
    const report = inspectHome(expected, { stale });

    if (options.verb === 'check') {
      const notes: string[] = [];
      if (
        options.allowExtensionsRoot === false &&
        report.extensions.present === false &&
        report.roots.some((root) => root.gate !== null)
      ) {
        notes.push(
          'a gated root is not installed; install needs --allow-extensions-root (Gate 1) to write it',
        );
      }
      const check = formatCheck(report, { notes });
      print(check.lines);
      return check.exitCode;
    }

    const plan = planApply(report, { allowGatedExtensions: options.allowExtensionsRoot });
    const planLines = plan.notes.map((note) => `note: ${note}`);
    if (plan.kind === 'blocked') {
      for (const blocked of plan.blocked) planLines.push(`blocked (${blocked.kind}): ${blocked.detail}`);
      planLines.push(`install: blocked sha=${resolved.shortSha} exit=${plan.exitCode}`);
      print(planLines);
      return plan.exitCode;
    }
    if (plan.kind === 'no-op') {
      // The tree already matches, but the record is what `check --identity recorded`
      // compares against, so an absent or corrupt one is repaired here rather than
      // leaving a home that install just called consistent failing its own check.
      if (options.identity === 'recorded') {
        const recordAbs = writeInstallRecord(options.home, options.project, payload.resolved);
        if (recordAbs !== null) planLines.push(`record: ${recordAbs}`);
      }
      planLines.push(`install: no changes; every owned destination matches sha=${resolved.shortSha}`);
      print(planLines);
      runPackages(options);
      return 0;
    }
    print(planLines);

    const faultRoot = options.fault?.startsWith('after-root:') ? options.fault.slice('after-root:'.length) : undefined;
    const applied = apply(
      plan,
      payload,
      { home: options.home, project: options.project, identity: options.identity },
      { faultAfterRoot: faultRoot, keepOldCopies: options.keepOldCopies },
    );

    // One array, one write: a `print(someString)` call would write the string
    // character by character, because `print` iterates its argument.
    const reportLines: string[] = [];
    for (const root of applied.roots) {
      reportLines.push(
        `root ${root.id}: ${root.status} ${root.destAbs} (+${root.added.length} ~${root.changed.length} -${root.removed.length})`,
      );
      if (root.removed.length > 0) reportLines.push(`  removed: ${listLimit(root.removed)}`);
      if (root.changed.length > 0) reportLines.push(`  replaced: ${listLimit(root.changed)}`);
    }
    for (const file of applied.files) reportLines.push(`file ${file.id}: ${file.status} ${file.destAbs}`);
    for (const seed of applied.seeds) reportLines.push(`seed ${seed.id}: ${seed.status} ${seed.destAbs}`);
    for (const deferred of applied.deferred) reportLines.push(`deferred: ${deferred} (gated root, no authority given)`);
    for (const note of applied.notes) reportLines.push(`note: ${note}`);
    if (applied.recordPath !== null) reportLines.push(`record: ${applied.recordPath}`);
    reportLines.push(`install: complete sha=${resolved.shortSha}`);
    print(reportLines);
    runPackages(options);
    return 0;
  } catch (error) {
    return exitCodeFor(reportError(error));
  } finally {
    removeTree(stage);
  }
}

if (isEntryPoint(import.meta.main, import.meta.url)) {
  process.exitCode = await main(process.argv.slice(2));
}
