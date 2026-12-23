// P1 tests: the single owned-path table and the guards derived from it. These are
// pure path/logic tests; the only filesystem use is a throw-away directory for
// collectPayload and extensionNames.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import {
  EXCLUDED_SOURCES,
  INSTALL_RECORD_REL,
  OWNED_FILES,
  OWNED_ROOTS,
  PROTECTED_PATHS,
  SEEDED_FILES,
  TABLE_VERSION,
  assertWritable,
  collectPayload,
  destinationsFor,
  extensionNames,
  findProtectedViolation,
  frameworkHomeOf,
  installRecordPath,
  loadOwnedTable,
  mapSourceToDest,
  projectExtensionRoot,
  protectedRoots,
  seedRelsForRoot,
  tableSelfCheck,
} from '../map.ts';
import { BmError } from '../util.ts';
import { cleanup, makeHome, makeProject, tempDir } from './fixture.ts';

const HOME = '/tmp/bm-map-home';
const PROJECT = '/tmp/bm-map-project';

test('table: declared shape, unique ids, and the split into roots, files and seeds', () => {
  const table = loadOwnedTable();
  assert.equal(TABLE_VERSION, 'bm-owned-table/v1');
  assert.equal(table.roots.length, 3);
  assert.equal(table.files.length, 1);
  assert.equal(table.seeds.length, 2);
  assert.ok(table.excluded.length >= 2, 'docs and README are declared excluded');

  const ids = [...table.roots.map((r) => r.id), ...table.files.map((f) => f.id), ...table.seeds.map((s) => s.id)];
  assert.equal(new Set(ids).size, ids.length, `duplicate id in ${ids.join(', ')}`);

  const rootIds = table.roots.map((root) => root.id);
  assert.deepEqual(rootIds.sort(), ['extensions', 'roles', 'skills']);
  for (const root of table.roots) {
    assert.ok(root.selections.length > 0, `${root.id} declares at least one selection`);
    const ownedRel = root.id === 'extensions' ? '.pi/agent/' : '.planning/orch/';
    assert.equal(root.destRel.startsWith(ownedRel), true, `${root.id} destination is an owned path`);
  }

  const extensionRoot = table.roots.find((root) => root.id === 'extensions');
  assert.ok(extensionRoot !== undefined && extensionRoot.gate !== null, 'extensions root is gated');
  for (const root of table.roots) {
    if (root.id !== 'extensions') assert.equal(Boolean(root.gate), false, `${root.id} is not gated`);
  }
});

test('table: loadOwnedTable hands out copies, so a caller cannot mutate the table', () => {
  const first = loadOwnedTable();
  first.roots[0].destRel = 'somewhere-else';
  first.roots[0].selections.length = 0;
  first.files.pop();
  const second = loadOwnedTable();
  assert.equal(second.roots[0].destRel, OWNED_ROOTS[0].destRel);
  assert.equal(second.roots[0].selections.length, OWNED_ROOTS[0].selections.length);
  assert.equal(second.files.length, OWNED_FILES.length);
  assert.equal(SEEDED_FILES.length, 2);
  assert.equal(EXCLUDED_SOURCES.length, second.excluded.length);
});

test('destinations: every root, file and seed resolves under the home framework dir', () => {
  const home = HOME;
  const frameworkHome = frameworkHomeOf(home);
  assert.equal(frameworkHome, path.join(home, '.pi/agent/orch/framework'));
  const dests = destinationsFor(home);

  assert.equal(dests.roots.length, 3);
  for (const root of dests.roots) {
    if (root.root.id === 'extensions') {
      assert.equal(root.destAbs, path.join(path.resolve(home), '.pi/agent/extensions'));
      continue;
    }
    assert.ok(root.destAbs.startsWith(frameworkHome + path.sep), `${root.root.id} dest under framework home`);
  }
  for (const file of dests.files) {
    assert.ok(file.destAbs.startsWith(frameworkHome + path.sep), `${file.file.id} dest under framework home`);
  }
  for (const seed of dests.seeds) {
    assert.ok(seed.destAbs.startsWith(frameworkHome + path.sep), `${seed.seed.id} dest under framework home`);
  }
  assert.equal(dests.recordAbs, installRecordPath(home));
  assert.equal(installRecordPath(home), path.join(frameworkHome, INSTALL_RECORD_REL));
  assert.equal(mapSourceToDest({ destRel: 'x/y', base: 'home' }, home), path.join(path.resolve(home), 'x/y'));

  const rolesDest = dests.roots.find((root) => root.root.id === 'roles');
  assert.equal(rolesDest?.destAbs, path.join(frameworkHome, '.planning/orch/roles'));
  assert.equal(projectExtensionRoot(PROJECT), path.join(path.resolve(PROJECT), '.pi/extensions'));
});

test('guard: the six protected record paths are guarded in both the home and the project', () => {
  assert.equal(PROTECTED_PATHS.length, 6);
  const roots = protectedRoots(HOME, PROJECT);
  assert.equal(roots.length, 12);
  const frameworkHome = frameworkHomeOf(HOME);
  assert.ok(roots.includes(path.join(frameworkHome, '.planning/ledger')));
  assert.ok(roots.includes(path.join(path.resolve(PROJECT), '.planning/ledger')));

  // Exact root, nested file, and a deeper tree all violate.
  assert.equal(findProtectedViolation(path.join(frameworkHome, '.planning/ledger'), roots), path.join(frameworkHome, '.planning/ledger'));
  assert.ok(findProtectedViolation(path.join(frameworkHome, '.planning/ledger/LEDGER.md'), roots) !== null);
  assert.ok(findProtectedViolation(path.join(PROJECT, '.planning/ledger/a/b/c.md'), roots) !== null);

  // Prefix look-alikes and owned destinations do not.
  assert.equal(findProtectedViolation(path.join(frameworkHome, '.planning/ledgerX/file.md'), roots), null);
  assert.equal(findProtectedViolation(path.join(frameworkHome, '.planning/orch/roles/orchestrator.md'), roots), null);
  assert.equal(findProtectedViolation(path.join(frameworkHome, '.planning/orch/install-record.json'), roots), null);
  assert.equal(findProtectedViolation(path.join(PROJECT, 'src/ledger.ts'), roots), null);

  // A `..` detour that lands back in a protected path is caught after resolution.
  const detour = path.join(frameworkHome, '.planning', 'orch', '..', 'ledger', 'x.md');
  assert.equal(path.resolve(detour), path.join(frameworkHome, '.planning/ledger/x.md'));
  assert.ok(findProtectedViolation(detour, roots) !== null);
});

test('guard: assertWritable refuses protected destinations and admits owned ones', () => {
  const roots = protectedRoots(HOME, PROJECT);
  const frameworkHome = frameworkHomeOf(HOME);
  assert.throws(
    () => assertWritable(path.join(frameworkHome, '.planning/specs/SPEC.md'), roots),
    (error: unknown) => error instanceof BmError && error.kind === 'guard',
  );
  assert.throws(
    () => assertWritable(path.join(PROJECT, '.planning/orch/handoffs/HANDOFF.md'), roots),
    (error: unknown) => error instanceof BmError && error.kind === 'guard',
  );
  for (const root of destinationsFor(HOME).roots) assertWritable(root.destAbs, roots);
  for (const file of destinationsFor(HOME).files) assertWritable(file.destAbs, roots);
  for (const seed of destinationsFor(HOME).seeds) assertWritable(seed.destAbs, roots);
});

test('tableSelfCheck: a clean home and project report no problems, both bases are checked', () => {
  assert.deepEqual(tableSelfCheck(HOME, PROJECT), []);

  const problemRoot = path.join(PROJECT, '.planning/ledger');
  const violation = findProtectedViolation(problemRoot, protectedRoots(HOME, PROJECT));
  assert.equal(violation, problemRoot, 'the project base is part of the guard set');
});

test('seeds: the seed sits inside the roles root at its top level and inside no other root', () => {
  const table = loadOwnedTable();
  const roles = table.roots.find((root) => root.id === 'roles');
  assert.ok(roles !== undefined);
  assert.deepEqual(seedRelsForRoot(roles, HOME), ['models.yaml', 'checks.yaml']);
  for (const root of table.roots) {
    if (root.id === 'roles') continue;
    assert.deepEqual(seedRelsForRoot(root, HOME), [], `${root.id} holds no seed`);
  }
});

test('extensionNames: top level only, dot entries ignored, missing root is empty', () => {
  const root = tempDir('extnames');
  try {
    const ext = path.join(root, 'extensions');
    assert.deepEqual(extensionNames(ext), []);
    fs.mkdirSync(path.join(ext, 'zeta'), { recursive: true });
    fs.mkdirSync(path.join(ext, 'alpha'), { recursive: true });
    fs.writeFileSync(path.join(ext, 'single.ts'), 'export {};\n');
    fs.writeFileSync(path.join(ext, '.hidden'), 'ignored\n');
    assert.deepEqual(extensionNames(ext), ['alpha', 'single.ts', 'zeta']);
  } finally {
    cleanup(root);
  }
});

test('collectPayload: a declared source missing from the fetched ref is a fetch failure', () => {
  const root = tempDir('payload-incomplete');
  try {
    const home = makeHome(root);
    const project = makeProject(root);
    assert.ok(home !== '' && project !== '');
    // An empty tree: every selection is missing.
    assert.throws(
      () => collectPayload(path.join(root, 'empty')),
      (error: unknown) => error instanceof BmError && error.kind === 'fetch',
    );
  } finally {
    cleanup(root);
  }
});
