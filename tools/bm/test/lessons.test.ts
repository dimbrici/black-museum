// `bm lessons` and `bm lessons learn` as an agent uses them: the real CLI in a real folder.

import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { afterEach, beforeEach, describe, test } from 'node:test';
import { CLI_PATH } from './fixture.ts';

let root: string;
let repo: string;

const bm = (args: string[], cwd = repo) => {
  const res = spawnSync(process.execPath, [CLI_PATH, ...args], { cwd, encoding: 'utf8' });
  return { code: res.status, out: res.stdout + res.stderr };
};
const put = (file: string, text: string) => fs.writeFileSync(path.join(repo, file), text);
const lesson = (extra: object = {}) => {
  put('lesson.json', JSON.stringify({ lesson: 'validate-first', rule: 'Check input before using it.', should_have: 'refuse an empty name', did: 'saved it', test: 'test_name.py', ...extra }));
  return ['lessons', 'learn', 'lesson.json'];
};
const stored = (name: string) => path.join(repo, '.planning/lessons', name);

beforeEach(() => {
  root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'bm-lessons-test-')));
  repo = path.join(root, 'app');
  fs.mkdirSync(repo);
  execFileSync('git', ['-C', repo, 'init', '-q']);
  put('test_name.py', 'assert save("") is None\n');
});
afterEach(() => fs.rmSync(root, { recursive: true, force: true }));

describe('bm lessons', () => {
  test('lists nothing yet, says how to add one, and writes nothing', () => {
    const res = bm(['lessons']);
    assert.equal(res.code, 0, res.out);
    assert.match(res.out, /no lessons yet/);
    assert.match(res.out, /bm lessons learn/);
    assert.equal(fs.existsSync(path.join(repo, '.planning')), false);
  });

  test('learns a lesson with the test file copied in, then lists it', () => {
    const learned = bm(lesson());
    assert.equal(learned.code, 0, learned.out);
    const id = /(B\d{8}-[0-9a-f]{8}) saved, linked to validate-first/.exec(learned.out)?.[1];
    assert.ok(id, learned.out);
    assert.match(fs.readFileSync(stored(`bugs/${id}.md`), 'utf8'), /assert save\(""\) is None/);
    assert.match(bm(['lessons']).out, /1 bug \(0 after the planner had it\) \| validate-first \| Check input/);
  });

  test("from a package's folder, writes to the repository", () => {
    const folder = path.join(`${repo}.worktrees`, 'T1');
    const git = (...args: string[]) => execFileSync('git', ['-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', ...args]);
    git('commit', '-qm', 'x', '--allow-empty', '--no-verify');
    git('worktree', 'add', '-q', folder);
    fs.copyFileSync(path.join(repo, 'test_name.py'), path.join(folder, 'test_name.py'));
    lesson();
    const res = bm(['lessons', 'learn', path.join(repo, 'lesson.json')], folder);
    assert.equal(res.code, 0, res.out);
    assert.equal(fs.readdirSync(stored('bugs')).length, 1);
    assert.equal(fs.existsSync(path.join(folder, '.planning')), false);
  });

  test('from a subfolder, writes to the top of the repository; outside one, refuses', () => {
    lesson();
    const sub = path.join(repo, 'src');
    fs.mkdirSync(sub);
    const res = bm(['lessons', 'learn', path.join(repo, 'lesson.json')], sub);
    assert.equal(res.code, 1, res.out);
    fs.copyFileSync(path.join(repo, 'test_name.py'), path.join(sub, 'test_name.py'));
    assert.equal(bm(['lessons', 'learn', path.join(repo, 'lesson.json')], sub).code, 0);
    assert.equal(fs.readdirSync(stored('bugs')).length, 1);
    assert.equal(fs.existsSync(path.join(sub, '.planning')), false);
    assert.match(bm(['lessons'], root).out, /not in a git repository/);
  });

  test('refuses without a failing test, and writes nothing', () => {
    for (const test_ of [undefined, 'missing.py']) {
      const res = bm(lesson({ test: test_ }));
      assert.notEqual(res.code, 0);
      assert.match(res.out, /failing test|cannot read/);
    }
    assert.equal(fs.existsSync(path.join(repo, '.planning')), false);
  });

  test('says what is wrong in the store after learning', () => {
    assert.equal(bm(lesson()).code, 0);
    fs.writeFileSync(stored('rules/typo.md'), 'rule: x\nbugs: B009\nstatus: on\n');
    assert.match(bm(lesson()).out, /WARNING: .*typo\.md links B009/);
  });

  test('warns when it lists a store with something wrong', () => {
    assert.equal(bm(lesson()).code, 0);
    fs.writeFileSync(stored('rules/typo.md'), 'rule: x\nbugs:\nstatus: of\n');
    assert.match(bm(['lessons']).out, /WARNING: .*typo\.md: status must be/);
  });

  test('refuses other words', () => {
    assert.equal(bm(['lessons', 'forget']).code, 1);
  });
});
