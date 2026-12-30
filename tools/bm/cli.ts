// bm — set the machine up once (`update`, run by npm's postinstall), point one
// repository at it (`init`), check both (`check`), and upgrade the CLI itself.
//
// Direct invocation works from a checkout (`node tools/bm/cli.ts <verb>`). The
// released form is the `@dimbrici/bm` package tarball attached to each GitHub
// Release (`npm i -g <release asset url>`), whose `bm` bin is `tools/bm/bin.ts`,
// bundled to `dist/bm.js`.

import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { GATE_USAGE, isGateVerb, runGate, type GateVerb } from './gates.ts';
import { LESSON_USAGE, runLessons } from './lessons.ts';
import { checkFlags, readPiPackages, type PiPackage } from './packages.ts';
import { runUpdate, type MachineOptions } from './machine.ts';
import {
  INSTALLED_FRAMEWORK_MARKER,
  readInstalledShortSha,
  repoExitCode,
  runCheck,
  runInit,
  type RepoContext,
} from './repo.ts';
import { shortShaOf } from './source.ts';
import { parseTargetVersion, runUpgrade, type ReleaseVersion } from './upgrade.ts';
import { EXIT_CODES, BmError, exitCodeFor, isEntryPoint, run, type ErrorKind } from './util.ts';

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

// `update` sets the machine up; `init` and `check` work on one repository;
// `upgrade` updates a globally installed `@dimbrici/bm` CLI in place.
type Verbs = 'update' | 'check' | 'init' | 'upgrade';

type Options = {
  verb: Verbs;
  remote: string;
  ref: string;
  home: string;
  project: string;
  frameworkRepo: string;
  withPackages: string[];
  withoutPackages: string[];
  keepOldCopies: boolean;
  dryRun: boolean;
  overwrite: boolean;
  postinstall: boolean;
  to: ReleaseVersion | null;
  force: boolean;
  fault: string | null;
  help: boolean;
  version: boolean;
};

export function usage(): string[] {
  return [
    'bm — set up the orch framework on this machine and in your repositories',
    '',
    'usage:',
    '  bm update  [--home <dir>] [--with <package>] [--without <package>]',
    '  bm init    [--project <dir>] [--dry-run] [--overwrite]',
    '  bm check   [--project <dir>]',
    '  bm upgrade [--to <version>] [--dry-run] [--force]',
    ...GATE_USAGE,
    ...LESSON_USAGE,
    '  bm --help',
    '  bm --version',
    '',
    'Installing the CLI sets the machine up (npm runs `bm update --postinstall`):',
    'the framework in ~/.pi/agent/orch, the pi extensions, the pi packages and the',
    'provider overrides in ~/.pi/agent/models.json. Run `bm update` again to refresh it,',
    'for example when npm ran with --ignore-scripts.',
    '`bm init` sets up one repository: it links .planning/orch/ to that setup, seeds',
    '.planning/orch/roles/models.yaml and checks.yaml once, and adds a managed block',
    'to .gitignore.',
    'If the machine setup is missing or stale, init runs the update first.',
    '`bm check` reports anything missing in the machine setup or in this repository.',
    '',
    '`open`, `next` and `verdict` take one task from the request to the merge, for an agent',
    'that works without the orchestrator. How to use them: .planning/orch/roles/client.md.',
    '`lessons` lists what this repository learned from its bugs; `lessons learn` adds one.',
    '`bm findings` lists, across all packages here, the bugs that reviews proved and whether',
    'the plan missed them, had them wrong, or had them right and the coder missed them.',
    '',
    'options:',
    '  --home <dir>            machine home (default: $HOME)',
    '  --project <dir>         consumer repository (default: cwd)',
    '  --framework <dir>       framework root to read (default: the installed package,',
    '                          or the checkout this CLI runs from)',
    '  --ref <ref>             ref to read from a checkout (default: main)',
    '  --remote <path|url>     update: read the payload from a git remote instead',
    '                          (development only)',
    '  --dry-run               init, upgrade: print the plan and write nothing',
    '  --overwrite             init: replace files under .planning/orch that this tool',
    '                          did not make',
    '  --postinstall           update: report a failure as a warning and exit 0, so',
    '                          npm install never fails because of the setup',
    '  --with <package>        update: add an optional pi package (repeatable)',
    '  --without <package>     update: remove it (repeatable). Both are remembered.',
    '  --to <version>          upgrade: install a specific release version (e.g. 0.2.0 or v0.2.0)',
    '  --force                 upgrade: reinstall even if already on the target version',
    '  --keep-old              keep the .old copies left by a replaced root',
    '  --fault <point>         test only: before-checkout | after-root:<id>',
    '',
    'exit codes:',
    ...Object.entries(EXIT_CODES).map(([kind, code]) => `  ${String(code).padStart(2)}  ${kind}`),
  ];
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
    ref: 'main',
    home: os.homedir(),
    project: process.cwd(),
    frameworkRepo: '',
    withPackages: [],
    withoutPackages: [],
    keepOldCopies: false,
    dryRun: false,
    overwrite: false,
    postinstall: false,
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

const REMOVED_VERBS: Record<string, string> = {
  install: '`bm install` is now `bm update`; installing the CLI already runs it, so run it only to refresh',
  diff: '`bm diff` is gone: a repository holds links, not copies, so there is nothing to compare; use `bm check`',
};

export function parseArgs(argv: string[]): Options {
  if (argv.length === 0) throw new BmError('usage', 'no verb given');
  const first = argv[0];
  if (first === '--help' || first === '-h' || first === 'help' || first === '--version' || first === '-V') {
    // Help and version never read the framework, so they must not resolve it:
    // a missing package.json here must not make them throw.
    return defaultOptions('check', { help: true, version: first === '--version' || first === '-V' });
  }
  if (first === 'upgrade') return parseUpgradeArgs(argv.slice(1));
  const removed = REMOVED_VERBS[first];
  if (removed !== undefined) throw new BmError('usage', removed);
  if (first !== 'update' && first !== 'check' && first !== 'init') {
    throw new BmError('usage', `unknown verb ${JSON.stringify(first)}; expected update, init, check, upgrade, open, next, verdict or findings`);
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
      case '--postinstall':
        options.postinstall = true;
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
  checkVerbFlags(options);
  return options;
}

// A flag that belongs to another verb is a usage error, never silently ignored.
function checkVerbFlags(options: Options): void {
  const belongsTo: Array<[string, boolean, Verbs[]]> = [
    ['--remote', options.remote !== '', ['update']],
    ['--postinstall', options.postinstall, ['update']],
    ['--with', options.withPackages.length > 0, ['update']],
    ['--without', options.withoutPackages.length > 0, ['update']],
    ['--overwrite', options.overwrite, ['init']],
    ['--dry-run', options.dryRun, ['init']],
  ];
  for (const [flag, given, verbs] of belongsTo) {
    if (given && !verbs.includes(options.verb)) {
      throw new BmError('usage', `${flag} belongs to ${verbs.join(', ')}, not ${options.verb}`);
    }
  }
  if (options.verb === 'update') checkFlags(piPackages(), { with: options.withPackages, without: options.withoutPackages });
}

function isGitCheckout(dir: string): boolean {
  return fs.existsSync(path.join(dir, '.git'));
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

const sink = (line: string): void => print([line]);

function reportError(error: unknown): ErrorKind {
  const kind: ErrorKind = error instanceof BmError ? error.kind : 'internal';
  const message = error instanceof Error ? error.message : String(error);
  print([`error (${kind}): ${message}`]);
  return kind;
}

function machineOptions(options: Options, softness: MachineOptions['softness']): MachineOptions {
  return {
    frameworkRepo: path.resolve(options.frameworkRepo),
    remote: options.remote === '' ? null : options.remote,
    ref: options.ref,
    home: path.resolve(options.home),
    project: path.resolve(options.project),
    packages: piPackages(),
    flags: { with: options.withPackages, without: options.withoutPackages },
    manifest: readPackageJson(packageRoot()),
    keepOldCopies: options.keepOldCopies,
    fault: options.fault,
    softness,
    sink,
  };
}

function runUpdateVerb(options: Options): number {
  try {
    return runUpdate(machineOptions(options, options.postinstall ? 'all' : 'strict'));
  } catch (error) {
    return exitCodeFor(reportError(error));
  }
}

function runRepoVerb(options: Options): number {
  try {
    const context: RepoContext = {
      project: path.resolve(options.project),
      frameworkRepo: path.resolve(options.frameworkRepo),
      ref: options.ref,
      home: path.resolve(options.home),
      dryRun: options.dryRun,
      overwrite: options.overwrite,
      machine: machineOptions(options, 'packages'),
      sink,
    };
    return (options.verb === 'init' ? runInit(context) : runCheck(context)).exitCode;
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
      sink,
    });
    return result.exitCode;
  } catch (error) {
    return exitCodeFor(reportError(error));
  }
}

function runLessonsVerb(args: string[]): number {
  try {
    return runLessons(args, sink);
  } catch (error) {
    if (error instanceof BmError && error.kind === 'usage') throw error;
    return exitCodeFor(reportError(error));
  }
}

async function runGateVerb(verb: GateVerb, args: string[]): Promise<number> {
  try {
    return await runGate(verb, args, sink);
  } catch (error) {
    // A refusal is an answer, and the usage would bury it.
    if (error instanceof BmError && error.kind === 'usage') throw error;
    return exitCodeFor(reportError(error));
  }
}

export async function main(argv: string[]): Promise<number> {
  let options: Options;
  try {
    if (isGateVerb(argv[0])) return await runGateVerb(argv[0], argv.slice(1));
    if (argv[0] === 'lessons') return runLessonsVerb(argv.slice(1));
    options = parseArgs(argv);
  } catch (error) {
    if (error instanceof BmError) {
      print([`bm: ${error.message}`, '', ...usage()]);
      return exitCodeFor(error.kind);
    }
    print([`bm: ${error instanceof Error ? error.message : String(error)}`]);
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
  if (options.verb === 'update') return runUpdateVerb(options);
  return runRepoVerb(options);
}

if (isEntryPoint(import.meta.main, import.meta.url)) {
  process.exitCode = await main(process.argv.slice(2));
}
