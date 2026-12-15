import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const script = fileURLToPath(new URL('../../framework/skills/write-pr/scripts/publish_pr.py', import.meta.url));

function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), 'write-pr-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const bodyFile = join(dir, 'body $(touch unexpected).md');
  const body = '## Why\n\nKeep `literal code` and $variables.\n';
  writeFileSync(bodyFile, body);
  const log = join(dir, 'calls.jsonl');
  writeFileSync(join(dir, 'gh'), `#!/usr/bin/env node
const fs = require('node:fs');
const args = process.argv.slice(2);
fs.appendFileSync(process.env.GH_TEST_LOG, JSON.stringify(args) + '\\n');
const view = args[1] === 'view';
if (process.env.GH_TEST_FAIL === (view ? 'view' : 'write')) {
  console.error('simulated gh failure');
  process.exit(1);
}
if (view) {
  console.log(JSON.stringify({ url: 'https://github.com/example/repo/pull/42', title: 'fix: title', body: 'Stored body after repository cleanup.' }));
} else {
  const path = args[args.indexOf('--body-file') + 1];
  fs.writeFileSync(process.env.GH_TEST_SENT, fs.readFileSync(path));
  console.log('https://github.com/example/repo/pull/42');
}
`, { mode: 0o755 });
  return {
    body,
    bodyFile,
    calls: () => readFileSync(log, 'utf8').trim().split('\n').map(JSON.parse),
    sent: () => readFileSync(join(dir, 'sent.md'), 'utf8'),
    run: (args, failure = '') => spawnSync('python3', [script, ...args, '--repo', 'example/repo', '--body-file', bodyFile], {
      encoding: 'utf8',
      env: { ...process.env, PATH: `${dir}:${process.env.PATH}`, GH_TEST_LOG: log, GH_TEST_SENT: join(dir, 'sent.md'), GH_TEST_FAIL: failure },
    }),
  };
}

const create = ['create', '--title', 'fix: preserve $text and `code`', '--base', 'main', '--head', 'fix/body'];

test('creates a draft assigned to the active account and returns stored text', (t) => {
  const f = fixture(t);
  const result = f.run(create);
  assert.equal(result.status, 0, result.stderr);
  const calls = f.calls();
  assert.equal(calls.length, 2);
  assert.ok(calls[0].includes('--draft'));
  assert.equal(calls[0][calls[0].indexOf('--assignee') + 1], '@me');
  assert.equal(calls[0][calls[0].indexOf('--title') + 1], create[2]);
  assert.equal(f.sent(), f.body);
  assert.equal(calls[1][2], 'https://github.com/example/repo/pull/42');
  assert.equal(JSON.parse(result.stdout).body, 'Stored body after repository cleanup.');
});

test('creates ready for review when requested', (t) => {
  const f = fixture(t);
  const result = f.run([...create, '--ready']);
  assert.equal(result.status, 0, result.stderr);
  assert.ok(!f.calls()[0].includes('--draft'));
});

test('edits the body without changing title, draft status or assignee', (t) => {
  const f = fixture(t);
  const result = f.run(['edit', '42']);
  assert.equal(result.status, 0, result.stderr);
  const calls = f.calls();
  assert.deepEqual(calls[0], ['pr', 'edit', '42', '--repo', 'example/repo', '--body-file', f.bodyFile]);
  assert.equal(calls[1][2], '42');
  assert.equal(f.sent(), f.body);
});

test('edits the title when supplied', (t) => {
  const f = fixture(t);
  const result = f.run(['edit', '42', '--title', 'fix: revised']);
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(f.calls()[0].slice(-2), ['--title', 'fix: revised']);
});

test('rejects an unreadable body before invoking gh', (t) => {
  const f = fixture(t);
  rmSync(f.bodyFile);
  const result = f.run(create);
  assert.equal(result.status, 2);
  assert.match(result.stderr, /cannot read body file/);
  assert.throws(f.calls, { code: 'ENOENT' });
});

test('a failed write stops without retrying or reading', (t) => {
  const f = fixture(t);
  const result = f.run(create, 'write');
  assert.equal(result.status, 1);
  assert.match(result.stderr, /PR write failed/);
  assert.match(result.stderr, /simulated gh failure/);
  assert.equal(f.calls().length, 1);
});

test('a failed read reports the successful write without repeating it', (t) => {
  const f = fixture(t);
  const result = f.run(create, 'view');
  assert.equal(result.status, 1);
  assert.match(result.stderr, /PR was written \(https:\/\/github.com\/example\/repo\/pull\/42\), but read-back failed/);
  assert.equal(f.calls().length, 2);
});
