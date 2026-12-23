// Machine setup: the one thing the CLI install does. `runUpdate` puts the framework,
// the pi extensions, the pi packages and the provider overrides in the home, from
// the package itself (or `--framework` / `--remote` when a developer says so).
// It is idempotent, so `bm update`, npm's postinstall and the repair that `bm init`
// runs are the same call.

import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { apply, writeInstallRecord } from './apply.ts';
import { expectedFromPayload, inspectHome, type CheckIdentity } from './inspect.ts';
import { localPayload } from './local-source.ts';
import { applyProviderOverrides, readProviderOverrides } from './overrides.ts';
import { installPackages, type Flags, type PiPackage } from './packages.ts';
import { listLimit, planApply } from './plan.ts';
import { materialize, resolveRef, type Payload } from './source.ts';
import { removeTree } from './util.ts';

export type MachineOptions = {
  frameworkRepo: string;
  remote: string | null; // a git remote instead of the framework root; development only
  ref: string;
  home: string;
  project: string;
  packages: PiPackage[];
  flags: Flags;
  manifest: unknown; // the package.json, for bm.providerOverrides
  keepOldCopies: boolean;
  fault: string | null;
  // 'strict' fails on any error; 'packages' reports a failed pi package as a warning
  // (init repairing a machine must not die because pi is not installed yet); 'all'
  // reports every failure as a warning and exits 0 (npm's postinstall).
  softness: 'strict' | 'packages' | 'all';
  sink: (line: string) => void;
};

const IDENTITY: CheckIdentity = 'current-ref';

// The machine is set up by npm, not by a launcher directory on PATH, so the
// prerequisites `install` used to demand do not apply here.
function inspect(options: MachineOptions, payload: Payload) {
  const report = inspectHome(
    expectedFromPayload(payload, { home: options.home, project: options.project, identity: IDENTITY }),
    { stale: null },
  );
  return { ...report, prerequisites: { missing: [], present: [], checked: [] } };
}

function sourcePayload(options: MachineOptions, stage: string): Payload {
  if (options.remote !== null) return materialize(resolveRef(options.remote, options.ref), stage, {
    faultBeforeCheckout: options.fault === 'before-checkout',
  });
  return localPayload(options.frameworkRepo, options.ref, stage);
}

// Whether the home already holds exactly this package's framework. Read-only.
export function machineIsCurrent(options: MachineOptions): { current: boolean; sha: string } {
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), 'bm-stage-'));
  try {
    const payload = sourcePayload(options, stage);
    const plan = planApply(inspect(options, payload), { allowGatedExtensions: true });
    return { current: plan.kind === 'no-op', sha: payload.resolved.shortSha };
  } finally {
    removeTree(stage);
  }
}

function applyFiles(options: MachineOptions, payload: Payload): { lines: string[]; code: number; changed: boolean } {
  const context = { home: options.home, project: options.project, identity: IDENTITY };
  const plan = planApply(inspect(options, payload), { allowGatedExtensions: true });
  const lines = plan.notes.map((note) => `note: ${note}`);
  if (plan.kind === 'blocked') {
    for (const blocked of plan.blocked) lines.push(`blocked (${blocked.kind}): ${blocked.detail}`);
    lines.push(`update: blocked sha=${payload.resolved.shortSha} exit=${plan.exitCode}`);
    return { lines, code: plan.exitCode, changed: false };
  }
  if (plan.kind === 'no-op') {
    // A machine set up by an earlier bm version has no list of installed files yet.
    writeInstallRecord(options.home, options.project, expectedFromPayload(payload, context));
    return { lines, code: 0, changed: false };
  }
  const faultRoot = options.fault?.startsWith('after-root:') ? options.fault.slice('after-root:'.length) : undefined;
  const applied = apply(plan, payload, context, { faultAfterRoot: faultRoot, keepOldCopies: options.keepOldCopies });
  for (const root of applied.roots) {
    lines.push(`root ${root.id}: ${root.status} ${root.destAbs} (+${root.added.length} ~${root.changed.length} -${root.removed.length})`);
    if (root.removed.length > 0) lines.push(`  removed: ${listLimit(root.removed)}`);
    if (root.changed.length > 0) lines.push(`  replaced: ${listLimit(root.changed)}`);
  }
  for (const file of applied.files) lines.push(`file ${file.id}: ${file.status} ${file.destAbs}`);
  for (const seed of applied.seeds) lines.push(`seed ${seed.id}: ${seed.status} ${seed.destAbs}`);
  for (const note of applied.notes) lines.push(`note: ${note}`);
  if (applied.recordPath !== null) lines.push(`record: ${applied.recordPath}`);
  return { lines, code: 0, changed: true };
}

function softFailure(options: MachineOptions, error: unknown, what: string): void {
  const message = error instanceof Error ? error.message : String(error);
  options.sink(`warning: ${what}: ${message}`);
  options.sink('run `bm update` to finish the machine setup');
}

function runStages(options: MachineOptions, payload: Payload): number {
  const { sink } = options;
  const files = applyFiles(options, payload);
  for (const line of files.lines) sink(line);
  if (files.code !== 0) return files.code;

  let packagesOk = true;
  try {
    installPackages({ packages: options.packages, flags: options.flags, home: options.home, project: options.project, sink });
  } catch (error) {
    if (options.softness === 'strict') throw error;
    softFailure(options, error, 'pi packages not installed');
    packagesOk = false;
  }
  const overrides = applyProviderOverrides(options.home, readProviderOverrides(options.manifest));
  if (overrides !== null) sink(`provider overrides: written ${overrides}`);

  const settled = !files.changed && overrides === null && packagesOk;
  sink(
    settled
      ? `update: no changes; the machine matches sha=${payload.resolved.shortSha}`
      : `update: complete sha=${payload.resolved.shortSha}`,
  );
  return 0;
}

export function runUpdate(options: MachineOptions): number {
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), 'bm-stage-'));
  try {
    const payload = sourcePayload(options, stage);
    options.sink(`bm update sha=${payload.resolved.shortSha} home=${path.resolve(options.home)}`);
    return runStages(options, payload);
  } catch (error) {
    if (options.softness !== 'all') throw error;
    softFailure(options, error, 'machine setup did not finish');
    return 0;
  } finally {
    removeTree(stage);
  }
}
