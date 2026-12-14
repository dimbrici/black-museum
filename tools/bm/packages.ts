// The optional pi packages `bm install` adds beside the framework. They are declared
// in the `bm.piPackages` table of this package's package.json and chosen with --with
// and --without. pi does the installing, into its own settings: this module only
// decides what to ask it for, and remembers the choices a caller made by hand.

import * as path from 'node:path';
import { assertWritable, frameworkHomeOf, protectedRoots } from './map.ts';
import { BmError, readJsonIfExists, run, whichBinary, writeFileAtomic } from './util.ts';

export type PiPackage = { name: string; source: string; default: boolean };
export type Choices = Record<string, boolean>;
export type Flags = { with: string[]; without: string[] };
export type PackageStep = { name: string; source: string; action: 'install' | 'remove' | 'skip' };

// Beside the install record, not inside it: that record is written for the
// `recorded` identity only, and a choice has to survive every run.
const CHOICES_REL = 'package-choices.json';

const asObject = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};

function readEntry(name: string, raw: unknown): PiPackage {
  const { source, default: byDefault } = asObject(raw);
  if (typeof source !== 'string' || source === '' || typeof byDefault !== 'boolean') {
    throw new BmError('internal', `package.json bm.piPackages.${name} needs a source string and a default boolean`);
  }
  return { name, source, default: byDefault };
}

export function readPiPackages(manifest: unknown): PiPackage[] {
  const table = asObject(asObject(asObject(manifest).bm).piPackages);
  return Object.entries(table).map(([name, raw]) => readEntry(name, raw));
}

export function checkFlags(packages: PiPackage[], flags: Flags): void {
  const known = packages.map((item) => item.name);
  for (const name of [...flags.with, ...flags.without]) {
    if (!known.includes(name)) {
      throw new BmError(
        'usage',
        `unknown package ${JSON.stringify(name)}; expected one of ${known.join(', ')}`,
      );
    }
  }
  const both = flags.with.find((name) => flags.without.includes(name));
  if (both !== undefined) throw new BmError('usage', `package ${both} is given to both --with and --without`);
}

// A flag beats a saved choice, which beats the default. Only --without removes: a
// package that is merely off is left alone, so one installed by hand stays.
export function planPackages(
  packages: PiPackage[],
  saved: Choices,
  flags: Flags,
): { steps: PackageStep[]; choices: Choices } {
  const choices: Choices = { ...saved };
  for (const name of flags.with) choices[name] = true;
  for (const name of flags.without) choices[name] = false;
  const steps = packages.map(({ name, source, default: byDefault }): PackageStep => {
    if (choices[name] ?? byDefault) return { name, source, action: 'install' };
    return { name, source, action: flags.without.includes(name) ? 'remove' : 'skip' };
  });
  return { steps, choices };
}

export function readChoices(home: string): Choices {
  const raw = asObject(readJsonIfExists(path.join(frameworkHomeOf(home), CHOICES_REL)));
  return Object.fromEntries(
    Object.entries(raw).filter((entry): entry is [string, boolean] => typeof entry[1] === 'boolean'),
  );
}

function saveChoices(home: string, project: string, choices: Choices): void {
  const target = path.join(frameworkHomeOf(home), CHOICES_REL);
  assertWritable(target, protectedRoots(home, project));
  writeFileAtomic(target, `${JSON.stringify(choices, null, 2)}\n`, 0o644);
}

function pi(home: string, args: string[]): { ok: boolean; detail: string } {
  // The same home the rest of the install writes to, whatever the caller's shell says.
  const env = { HOME: path.resolve(home), PI_CODING_AGENT_DIR: path.join(path.resolve(home), '.pi', 'agent') };
  const result = run('pi', args, { env });
  const detail = (result.stderr || result.stdout).trim().split('\n').slice(-3).join(' | ');
  return { ok: result.code === 0, detail };
}

function runStep(home: string, step: PackageStep): string {
  if (step.action === 'skip') return `package ${step.name}: off`;
  const result = pi(home, [step.action, step.source]);
  if (step.action === 'remove') {
    // pi fails when there is nothing to remove, which is what the caller asked for.
    return `package ${step.name}: ${result.ok ? 'removed' : `not removed: ${result.detail}`}`;
  }
  if (!result.ok) throw new BmError('fetch', `pi install ${step.source} failed: ${result.detail}`);
  return `package ${step.name}: installed ${step.source}`;
}

export type PackageRun = {
  packages: PiPackage[];
  flags: Flags;
  home: string;
  project: string;
  authorised: boolean;
  sink: (line: string) => void;
};

// Extensions are code pi runs, so packages need the same authority as the
// extensions root. Throws BmError when pi is missing or an install fails.
export function installPackages({ packages, flags, home, project, authorised, sink }: PackageRun): void {
  const saved = readChoices(home);
  const { steps, choices } = planPackages(packages, saved, flags);
  if (!authorised) {
    for (const step of steps) {
      if (step.action === 'install') sink(`deferred: package ${step.name} (needs --allow-extensions-root)`);
    }
    return;
  }
  if (flags.with.length + flags.without.length > 0) saveChoices(home, project, choices);
  if (steps.some((step) => step.action !== 'skip') && whichBinary('pi', process.env) === null) {
    throw new BmError('prerequisite', 'pi is not on PATH, so no pi package was installed or removed');
  }
  for (const step of steps) sink(runStep(home, step));
}
