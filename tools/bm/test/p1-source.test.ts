// P1 tests: ref resolution and payload staging. Every case uses a local bare
// repository built by fixture.ts; nothing here touches the network or a real home.

import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import test from 'node:test';
import { collectPayload } from '../map.ts';
import { materialize, resolveRef, shortShaOf } from '../source.ts';
import { BmError } from '../util.ts';
import {
  EXCLUDED_FROM_PAYLOAD,
  FIXTURE_TREE,
  SEED_SOURCE,
  cleanup,
  makeRemote,
  tempDir,
} from './fixture.ts';

function isBmErrorOfKind(error: unknown, kind: string): boolean {
  return error instanceof BmError && error.kind === kind;
}

function expectFetchError(fn: () => unknown, label: string): BmError {
  try {
    fn();
  } catch (error) {
    assert.ok(isBmErrorOfKind(error, 'fetch'), `${label}: expected fetch error, got ${String(error)}`);
    return error as BmError;
  }
  throw new Error(`${label}: expected a fetch error, nothing was thrown`);
}

test('resolveRef: branch name resolves to a full sha and a 12-character short sha', () => {
  const root = tempDir('resolve');
  try {
    const fx = makeRemote(root);
    const resolved = resolveRef(fx.bare, 'main');
    assert.equal(resolved.sha, fx.sha);
    assert.match(resolved.sha, /^[0-9a-f]{40}$/);
    assert.equal(resolved.shortSha, fx.sha.slice(0, 12));
    assert.equal(resolved.shortSha.length, 12);
    assert.equal(resolved.ref, 'main');
  } finally {
    cleanup(root);
  }
});

test('resolveRef: a full sha is accepted as written, a short sha expands to exactly one tip', () => {
  const root = tempDir('resolve-sha');
  try {
    const fx = makeRemote(root);
    assert.equal(resolveRef(fx.bare, fx.sha).sha, fx.sha);
    const short = shortShaOf(fx.sha);
    assert.equal(resolveRef(fx.bare, short).sha, fx.sha);
    assert.equal(resolveRef(fx.bare, short).shortSha, short);
  } finally {
    cleanup(root);
  }
});

test('resolveRef: unknown ref and unreachable remote are fetch failures, not silent fallbacks', () => {
  const root = tempDir('resolve-bad');
  try {
    const fx = makeRemote(root);
    expectFetchError(() => resolveRef(fx.bare, 'no-such-branch'), 'unknown ref');
    expectFetchError(() => resolveRef(path.join(root, 'missing.git'), 'main'), 'missing remote');

    // An ambiguous short sha must not be guessed either.
    const ambiguous = '0000000';
    expectFetchError(() => resolveRef(fx.bare, ambiguous), 'unmatched short sha');
  } finally {
    cleanup(root);
  }
});

test('materialize: stages exactly the payload, with payload hashes and file modes', () => {
  const root = tempDir('materialize');
  try {
    const fx = makeRemote(root);
    const resolved = resolveRef(fx.bare, 'main');
    const staging = path.join(root, 'staging');
    const payload = materialize(resolved, staging, { workRoot: root });

    const expected = collectPayload(fx.work);
    assert.equal(payload.files.length, expected.length);
    assert.deepEqual(
      payload.files.map((file) => file.sourcePath).sort(),
      expected.map((file) => file.sourcePath).sort(),
    );

    for (const file of payload.files) {
      assert.ok(fs.existsSync(file.stagingAbs), `staged ${file.sourcePath}`);
      const mode = fs.statSync(file.stagingAbs).mode & 0o111;
      assert.equal((mode !== 0), file.exec, `exec bit of ${file.sourcePath}`);
    }

    const startAgent = payload.files.find((file) => file.sourcePath === 'framework/helpers/start-agent.sh');
    assert.ok(startAgent !== undefined, 'start-agent.sh is in the payload');
    assert.equal(startAgent.exec, true);

    // Nothing staged outside the payload.
    const staged: string[] = [];
    const visit = (dir: string) => {
      for (const name of fs.readdirSync(dir)) {
        const abs = path.join(dir, name);
        if (fs.statSync(abs).isDirectory()) visit(abs);
        else staged.push(path.relative(staging, abs).split(path.sep).join('/'));
      }
    };
    visit(staging);
    assert.deepEqual(staged.sort(), payload.files.map((file) => file.sourcePath).sort());

    // No scratch checkout left behind under the work root.
    assert.deepEqual(fs.readdirSync(root).filter((name) => name.startsWith('bm-fetch-')), []);
  } finally {
    cleanup(root);
  }
});

test('materialize: the payload excludes docs and README, and carries the seed apart from the roots', () => {
  const root = tempDir('materialize-selection');
  try {
    const fx = makeRemote(root);
    const payload = materialize(resolveRef(fx.bare, 'main'), path.join(root, 'staging'), { workRoot: root });
    const staged = payload.files.map((file) => file.sourcePath);
    for (const excluded of EXCLUDED_FROM_PAYLOAD) {
      assert.equal(staged.includes(excluded), false, `${excluded} must not be staged`);
    }
    // The seed is carried in the payload as a seed (rootId null), not as a root file,
    // and it lands at the root's top level.
    const seed = payload.files.find((file) => file.sourcePath === SEED_SOURCE);
    assert.ok(seed !== undefined, 'seed is in the payload');
    assert.equal(seed.rootId, null);
    assert.equal(seed.relInRoot, path.basename(SEED_SOURCE));
    assert.equal(
      payload.files.filter((file) => file.sourcePath === SEED_SOURCE && file.rootId !== null).length,
      0,
      'the seed belongs to no replaced root',
    );
    assert.equal(staged.length, 25, `expected 25 payload files, got ${staged.length}: ${staged.join(', ')}`);
    // Every other fixture file is accounted for as either payload or excluded.
    const accounted = new Set([...staged, ...EXCLUDED_FROM_PAYLOAD]);
    for (const rel of Object.keys(FIXTURE_TREE)) {
      assert.ok(accounted.has(rel), `${rel} is neither staged nor declared excluded`);
    }
  } finally {
    cleanup(root);
  }
});

test('materialize: aborts before checkout leave no staged file and no residue', () => {
  const root = tempDir('materialize-fault');
  try {
    const fx = makeRemote(root);
    const staging = path.join(root, 'staging');
    const resolved = resolveRef(fx.bare, 'main');
    expectFetchError(
      () => materialize(resolved, staging, { workRoot: root, faultBeforeCheckout: true }),
      'fault before checkout',
    );
    assert.deepEqual(fs.readdirSync(root).filter((name) => name.startsWith('bm-fetch-')), []);
    const leftovers = fs.existsSync(staging) ? fs.readdirSync(staging) : [];
    assert.deepEqual(leftovers, [], 'staging dir holds no payload after an aborted fetch');
  } finally {
    cleanup(root);
  }
});

test('materialize: a sha that the remote does not have is a fetch failure', () => {
  const root = tempDir('materialize-missing-sha');
  try {
    const fx = makeRemote(root);
    const fake = { remote: fx.bare, ref: 'main', sha: 'f'.repeat(40), shortSha: 'f'.repeat(12) };
    expectFetchError(
      () => materialize(fake, path.join(root, 'staging'), { workRoot: root }),
      'missing sha',
    );
    assert.deepEqual(fs.readdirSync(root).filter((name) => name.startsWith('bm-fetch-')), []);
  } finally {
    cleanup(root);
  }
});
