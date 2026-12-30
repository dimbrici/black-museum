// `bm open`, `bm next` and `bm verdict` as a client agent uses them: the real CLI, the real Python
// helpers and a real Git repository, from the task to the merge. The test plays the client and its
// reviewer. Neither Pi nor herdr is on the PATH.
//
// Needs python3 with PyYAML, like the helpers; without them it skips with an UNVERIFIED reason.

import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { afterEach, beforeEach, describe, test } from 'node:test';
import { readDispatches } from '../../../pi-extensions/lib/lanes.ts';
import { CLI_PATH, REPO_ROOT } from './fixture.ts';

/** A tool of the Orchestrator's Pi session, which someone in a terminal does not have. */
const PI_TOOL = /orch_|bm_(open|next|check_specs)|ledger_add/;
const noYaml = spawnSync('python3', ['-c', 'import yaml']).status !== 0;
const skip = noYaml ? 'UNVERIFIED: needs python3 with PyYAML' : false;

const TASK = 'Make `add` handle three numbers. Two numbers must still work.\n';
const no = { answer: 'no' };
const WORK = {
  objective: 'make add handle three numbers',
  risk_answers: { clock: no, same_moment: no, cannot_undo: no, access: no, exact_result: no, one_place: no },
  owned_paths: ['calc.py', 'test_calc.py'],
  contract: [{ claim: 'add takes three numbers', evidence: 'test_calc.py' }],
  checks: ['python3 test_calc.py'],
  specs_none: 'no spec covers it',
};
const SIMPLE = {
  ...WORK.risk_answers,
  exact_result: { answer: 'yes', quote: 'three numbers' },
  one_place: { answer: 'yes', quote: 'Make add handle' },
};
const SHOWN = { C1: 'test_calc.py adds 1, 2 and 3' };
const GOOD = 'def add(a, b, c=0):\n    return a + b + c\n';
const WRONG = 'def add(a, b, c=0):\n    return a + b\n';
/** A case that the wrong code passes too. */
const EASY = { claim: 'C1', quote: 'handle three numbers', run: 'python3 test_calc.py' };
const CASE = { claim: 'C1', quote: 'handle three numbers', run: 'python3 -c "from calc import add; assert add(1, 2, 3) == 6"' };

let root: string;
let repo: string;

const git = (...args: string[]) => execFileSync('git', ['-C', repo, ...args], { encoding: 'utf8' }).trim();
const put = (file: string, text: string) => fs.writeFileSync(path.join(root, file), text);
const json = (file: string, value: unknown) => {
  put(file, JSON.stringify(value));
  return path.join(root, file);
};
const folder = () => path.join(`${repo}.worktrees`, 'T1');
const ledger = () => fs.readFileSync(path.join(repo, '.planning/ledger/T1.md'), 'utf8');
const states = () => [...ledger().matchAll(/^## (.*)$/gm)].map((match) => match[1]);

function bm(args: string[], cwd = repo) {
  const env = { ...process.env, PATH: `${path.join(root, 'bin')}${path.delimiter}${process.env.PATH}`, ORCH_HOME: path.join(root, 'state'), HERDR_BIN: '/nonexistent' };
  const res = spawnSync(process.execPath, [CLI_PATH, ...args], { cwd, env, encoding: 'utf8' });
  return { code: res.status, out: res.stdout + res.stderr };
}
/** Run it, and expect it to go on or to say what is needed. */
function next(...extra: string[]) {
  const res = bm(['next', 'T1', ...extra]);
  assert.equal(res.code, 0, res.out);
  return res.out;
}
const open = (work: object = WORK) => bm(['open', json('work.json', work), '--request', path.join(root, 'task.md')]);
const handIn = (shown: object = SHOWN, ...extra: string[]) => next('--done', json('shown.json', shown), ...extra);
const verdict = (result: object) => bm(['verdict', 'T1', json('verdict.json', result)]);

/** The reviewer's report, from its brief on disk. */
function writeReview(text = 'OK\n') {
  fs.writeFileSync(readDispatches(repo, 'T1').review!.report, text);
}
function code(text: string) {
  fs.writeFileSync(path.join(folder(), 'calc.py'), text);
}

const saveWorker = (implementation: object) => {
  const file = path.join(repo, '.planning/ledger/T1.lanes.json');
  const lanes = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
  fs.writeFileSync(file, JSON.stringify({ ...lanes, implementation }));
};
/** What the orchestrator leaves on record when it starts a worker. Without a brief the worker counts as gone. */
function orchestratorsWorker(result: object | null, extra: object = {}, { gone = false } = {}) {
  const report = path.join(root, 'worker.md');
  put('worker.md', 'report\n');
  if (!gone) put('worker.brief.md', 'brief\n');
  const started = { n: 1, agent: 't1_executor', task: 'T1-EXECUTOR1', report, cycle: 0, head: null, armedAt: Date.now() - 5000, returned: 0 };
  saveWorker({ ...started, ...extra });
  if (result) json('worker.md.result.json', { kind: 'implementation', by: 'orch_report', ...result });
}
function assertForTheOrchestrator(answer: string) {
  assert.match(answer, /NEXT: tell the human[^]*only the orchestrator/);
  assert.match(answer, /t1_executor/);
  assert.doesNotMatch(answer, PI_TOOL);
}

beforeEach(() => {
  root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'bm-gates-test-')));
  repo = path.join(root, 'app');
  fs.mkdirSync(repo);
  git('init', '-q', '-b', 'main');
  git('config', 'user.name', 'Test');
  git('config', 'user.email', 'test@example.com');
  git('config', 'commit.gpgsign', 'false');
  put('app/calc.py', 'def add(a, b):\n    return a + b\n');
  put('app/test_calc.py', 'from calc import add\nassert add(1, 2) == 3\n');
  put('app/.gitignore', '.planning/\n');
  put('task.md', TASK);
  // The judge asks a model through Pi. No test may reach a real one.
  fs.mkdirSync(path.join(root, 'bin'));
  fs.writeFileSync(path.join(root, 'bin', 'pi'), `#!/bin/sh\ncat > ${path.join(root, 'asked.md')}\necho '{"verdicts": [{"finding": 1, "verdict": "real", "why": "the task asked for three", "plan": "yes", "plan_why": "the plan did not say"}]}'\n`, { mode: 0o755 });
  git('add', '-A');
  git('commit', '-qm', 'init');
  const orch = path.join(repo, '.planning/orch');
  const framework = path.join(REPO_ROOT, 'framework');
  for (const from of ['helpers', 'roles']) fs.cpSync(path.join(framework, from), path.join(orch, 'roles'), { recursive: true });
  fs.cpSync(path.join(framework, 'skills'), path.join(orch, 'skills'), { recursive: true });
});
afterEach(() => fs.rmSync(root, { recursive: true, force: true }));

describe('a client agent without an orchestrator', { skip }, () => {
  test('medium risk: a wrong change fails its review, gets one fix round and merges', () => {
    const opened = open();
    assert.equal(opened.code, 0, opened.out);
    assert.match(opened.out, /medium-risk/);
    assert.match(opened.out, /NEXT: run `bm next T1`/);

    assert.ok(next().includes(`The work is yours, in ${folder()}`));
    code(WRONG);
    const review = handIn();
    assert.match(review, /start a fresh agent/i);
    const brief = /\S+\.brief\.md/.exec(review)![0];
    const text = fs.readFileSync(brief, 'utf8');
    assert.ok(text.includes(TASK.trim()), 'the reviewer reads the human, not only the contract');
    assert.match(text, /bm verdict T1/);

    // Asked again before the verdict, it says the same and starts nothing.
    assert.ok(next().includes(brief));
    assert.equal(readDispatches(repo, 'T1').review!.n, 1);

    writeReview('add(1, 2, 3) gives 3\n');
    const refused = verdict({ outcome: 'pass', cases: [CASE] });
    assert.notEqual(refused.code, 0);
    assert.match(refused.out, /case 1/);
    assert.equal(verdict({ outcome: 'fail', cases: [{ ...CASE, plan: 'right' }] }).code, 0);
    assert.match(verdict({ outcome: 'pass', cases: [EASY] }).out, /already in/);
    const learned = bm(['findings']);
    assert.equal(learned.code, 0, learned.out);
    assert.match(learned.out, /1 package reviewed, 1 bug proved[^]*Right in the plan[^]*- T1: handle three numbers/);

    const fix = next();
    assert.match(fix, /fix cycle 1/);
    assert.ok(fix.includes(readDispatches(repo, 'T1').review!.report), 'it names the findings');
    assert.ok(fix.includes(readDispatches(repo, 'T1').implementation!.own!));
    code(GOOD);
    assert.match(handIn(), /Addressed findings/, 'a fix says what it did about each finding');
    assert.match(handIn({ ...SHOWN, fixed: 'the third number is added now' }), /start a fresh agent/i);
    writeReview();
    assert.equal(verdict({ outcome: 'pass', cases: [CASE] }).code, 0);

    assert.match(next(), /--approved/);
    assert.equal(git('log', '--format=%s', 'main'), 'init');
    assert.match(next('--approved', 'yes, merge it'), /is merged/);
    assert.equal(fs.readFileSync(path.join(repo, 'calc.py'), 'utf8'), GOOD);
    assert.equal(states().at(-1), 'INTEGRATED');
    assert.match(ledger(), /human: yes, merge it/);
    for (const name of [PI_TOOL, /Orchestrator itself/]) assert.doesNotMatch(ledger(), name);
  });

  test('after the merge, the bug the review proved is in the lesson store with the judge\'s verdict', () => {
    open();
    next();
    code(WRONG);
    handIn();
    writeReview('add(1, 2, 3) gives 3\n');
    assert.equal(verdict({ outcome: 'fail', cases: [CASE] }).code, 0);
    next();
    code(GOOD);
    handIn({ ...SHOWN, fixed: 'c is added' });
    writeReview();
    assert.equal(verdict({ outcome: 'pass', cases: [CASE] }).code, 0);
    assert.ok(!fs.existsSync(path.join(repo, '.planning/lessons')), 'nothing before the merge');
    next();
    const merged = next('--approved', 'yes, merge it');
    assert.match(merged, /integrated: T1 is merged[^]*lessons: 1 new bug saved; the judge passed 1 on to become a lesson and kept 0 aside\./);
    const [bug] = fs.readdirSync(path.join(repo, '.planning/lessons/bugs'));
    assert.match(fs.readFileSync(path.join(repo, '.planning/lessons/verdicts', bug), 'utf8'), /^verdict: real$/m);
    assert.match(fs.readFileSync(path.join(root, 'asked.md'), 'utf8'), /Make `add` handle three numbers[^]*return a \+ b\n[^]*Finding 1/);
  });

  test('a failed review counts, also when the client changes the code and hands it in at once', () => {
    open();
    next();
    code(WRONG);
    handIn();
    writeReview('add(1, 2, 3) gives 3\n');
    verdict({ outcome: 'fail', cases: [CASE] });
    code(`${WRONG}# reworded\n`);
    assert.match(handIn(), /not handed in[^]*fix cycle 1/i);
    assert.match(handIn({ ...SHOWN, fixed: 'reworded' }), /start a fresh agent/i);
    writeReview();
    const weaker = verdict({ outcome: 'pass', cases: [EASY] });
    assert.notEqual(weaker.code, 0, 'the case that failed before still has to pass');
    assert.equal(verdict({ outcome: 'fail', cases: [CASE] }).code, 0);

    code(GOOD);
    for (const answer of [handIn({ ...SHOWN, fixed: 'now it adds' }), next()]) assert.match(answer, /still fails after 1 fix cycle/);
    assert.equal(git('log', '--format=%s', 'main'), 'init');
  });

  test('when the code changed during the review, a pass does not count, but a fail does', () => {
    open();
    next();
    code(GOOD);
    handIn();
    writeReview();
    code(WRONG);
    assert.match(verdict({ outcome: 'pass', cases: [CASE] }).out, /does not count[^]*changed: \S*calc\.py/);
    assert.match(handIn(), /start a fresh agent/i);
    writeReview('add(1, 2, 3) gives 3\n');
    code(GOOD);
    assert.match(verdict({ outcome: 'fail', cases: [CASE] }).out, /is in: fail/);
    assert.match(handIn(), /not handed in[^]*fix cycle 1/i);
  });

  test('a package is corrected after its review started', () => {
    open();
    next();
    code(WRONG);
    handIn();
    writeReview('add(1, 2, 3) gives 3\n');
    verdict({ outcome: 'fail', cases: [CASE] });
    const claim = { claim: 'add takes up to three numbers', evidence: 'test_calc.py' };
    const corrected = open({ replaces: 'T1', contract: [claim] });
    assert.equal(corrected.code, 0, corrected.out);
    assert.match(corrected.out, /It replaces T1/);
  });

  test('low risk: no reviewer, and every answer names bm commands only', () => {
    const answers = [open({ ...WORK, risk_answers: SIMPLE }).out, next()];
    assert.match(answers[0], /low-risk/);
    code(GOOD);
    answers.push(handIn(), next('--approved', 'merge it'));
    assert.match(answers.at(-1)!, /is merged/);
    assert.doesNotMatch(answers.join('\n'), PI_TOOL);
  });

  test('a package that the orchestrator halted is for the orchestrator, and the answer says so', () => {
    open();
    for (const state of ['BLOCKED', 'ESCALATED']) {
      fs.appendFileSync(path.join(repo, '.planning/ledger/T1.md'), `\n## ${state}\n\nwaits for a decision\n`);
      const answer = next();
      assert.match(answer, new RegExp(`the ledger says ${state}`));
      assert.match(answer, /only the orchestrator/);
      assert.match(answer, /NEXT: tell the human/);
      assert.doesNotMatch(answer, PI_TOOL);
    }
  });

  describe('a worker that the orchestrator started', () => {
    for (const [name, result, extra] of [
      ['has not reported', null, {}],
      ['asks something', { outcome: 'question', reason: 'which one?' }, {}],
      ['stopped', { outcome: 'blocked', reason: 'no key' }, {}],
      ['handed in work that a check refuses', { outcome: 'ready' }, {}],
      ['got refused work back twice', { outcome: 'ready' }, { returned: 2 }],
    ] as const) {
      test(`${name}: only the orchestrator can go on with it`, () => {
        open();
        orchestratorsWorker(result, extra);
        const answer = next();
        assertForTheOrchestrator(answer);
        if (result && 'reason' in result) assert.ok(answer.includes(result.reason));
        if (result?.outcome === 'ready') assert.match(answer, /FAIL commit/);
      });
    }

    test('is still there: its package cannot be replaced', () => {
      open();
      orchestratorsWorker(null);
      const refused = open({ replaces: 'T1' });
      assert.notEqual(refused.code, 0);
      assertForTheOrchestrator(refused.out);
    });

    test('is gone after a check refused its work: the client goes on itself', () => {
      open();
      orchestratorsWorker({ outcome: 'ready' }, {}, { gone: true });
      const answer = next();
      assert.match(answer, /FAIL commit[^]*is gone\. NEXT: run `bm next T1`/);
      assert.doesNotMatch(answer, PI_TOOL);
      assert.match(next(), /The work is yours/);
    });

    /** Accepted work of the orchestrator's worker, waiting for the approval. */
    function accepted({ gone }: { gone: boolean }) {
      open();
      next();
      code(GOOD);
      handIn();
      writeReview();
      verdict({ outcome: 'pass', cases: [CASE] });
      next();
      const { own, report, ...worker } = readDispatches(repo, 'T1').implementation!;
      if (!gone) fs.writeFileSync(path.resolve(repo, report).replace(/\.md$/, '.brief.md'), 'the brief\n');
      saveWorker({ ...worker, report });
    }
    function meanwhile() {
      put('app/calc.py', 'def add(a, b):\n    return b + a\n');
      git('commit', '-qam', 'meanwhile');
    }

    test('made a branch that conflicts, and is still there: only the orchestrator can go on with it', () => {
      accepted({ gone: false });
      meanwhile();
      const answer = next('--approved', 'merge it');
      assert.match(answer, /calc\.py/);
      assertForTheOrchestrator(answer);
      assert.equal(spawnSync('git', ['-C', folder(), 'rev-parse', '-q', '--verify', 'MERGE_HEAD']).status, 1, 'its folder was changed');
    });

    test('made a branch that conflicts, and is gone: the client sorts it out', () => {
      accepted({ gone: true });
      meanwhile();
      const answer = next('--approved', 'merge it');
      assert.match(answer, /calc\.py[^]*conflict markers[^]*--done/);
      assert.doesNotMatch(answer, PI_TOOL);
      code(GOOD);
      assert.match(handIn(), /start a fresh agent/i);
    });

    test('made a branch that fails its checks beside the new base, and is gone: the client sorts it out', () => {
      accepted({ gone: true });
      put('app/test_calc.py', 'from calc import add\nassert add(1, 2) == 3\nimport other\n');
      put('app/other.py', 'from calc import add\nassert add.__code__.co_argcount == 2\n');
      git('add', '-A');
      git('commit', '-qm', 'meanwhile');
      const answer = next('--approved', 'merge it');
      assert.match(answer, /The other side is now in your folder[^]*NEXT: run `bm next T1 --done/);
      assert.ok(fs.existsSync(path.join(folder(), 'other.py')));
    });

    for (const kind of ['fix1', 'merge']) {
      test(`got a ${kind} brief of its own: it counts as there`, () => {
        open();
        orchestratorsWorker(null, {}, { gone: true });
        put(`worker.${kind}.brief.md`, 'brief\n');
        assertForTheOrchestrator(next());
      });
    }

    test('made a branch that cannot merge now, for a reason outside it', () => {
      accepted({ gone: false });
      put('app/calc.py', 'not committed\n');
      const answer = next('--approved', 'merge it');
      assert.match(answer, /not clean[^]*NEXT: put that right, then run `bm next T1`/);
      assert.doesNotMatch(answer, PI_TOOL);
      git('checkout', '-q', 'calc.py');
      assert.match(next(), /is merged/);
    });
  });

  test('a conflict with the base comes back into the folder, and the new code is reviewed again', () => {
    open();
    next();
    code(GOOD);
    handIn();
    writeReview();
    verdict({ outcome: 'pass', cases: [CASE] });
    assert.match(next(), /--approved/);
    put('app/calc.py', 'def add(a, b):\n    return b + a\n');
    git('commit', '-qam', 'meanwhile');
    assert.match(next('--approved', 'merge it'), /calc\.py[^]*conflict markers[^]*--done/);
    code(GOOD);
    assert.match(handIn(), /start a fresh agent/i);
    writeReview();
    verdict({ outcome: 'pass', cases: [CASE] });
    assert.match(next(), /The code changed after they approved it/);
    assert.match(next('--approved', 'still fine'), /is merged/);
  });

  test('high risk is left to the orchestrator', () => {
    const opened = open({ ...WORK, risk_answers: { ...WORK.risk_answers, cannot_undo: { answer: 'yes', quote: 'three numbers' } } });
    assert.match(opened.out, /high-risk[^]*needs the orchestrator/);
    assert.match(next(), /needs the orchestrator/);
    assert.equal(fs.existsSync(folder()), false);
  });

  test('a reviewer that could not judge is followed by a new one', () => {
    open();
    next();
    code(GOOD);
    handIn();
    writeReview('no python here\n');
    assert.match(verdict({ outcome: 'insufficient' }).out, /needs a reason/);
    assert.equal(verdict({ outcome: 'insufficient', reason: 'no python' }).code, 0);
    assert.match(next(), /no python[^]*bm verdict T1/);
    writeReview();
    assert.equal(verdict({ outcome: 'pass', cases: [CASE] }).code, 0);
    assert.match(next(), /--approved/);
  });

  test('a review whose brief was never written is opened again', () => {
    open();
    next();
    code(GOOD);
    fs.rmSync(/\S+\.brief\.md/.exec(handIn())![0]);
    const again = /\S+\.brief\.md/.exec(next())![0];
    assert.ok(fs.existsSync(again));
    assert.equal(readDispatches(repo, 'T1').review!.n, 2);
  });

  test('it works from the package folder too', () => {
    open();
    next();
    code(GOOD);
    assert.match(bm(['next', 'T1', '--done', json('shown.json', SHOWN)], folder()).out, /start a fresh agent/i);
  });
});

describe('what the commands refuse', { skip }, () => {
  test('a quote the request does not hold opens nothing', () => {
    const invented = { ...SIMPLE, one_place: { answer: 'yes', quote: 'only one function' } };
    const res = open({ ...WORK, risk_answers: invented });
    assert.notEqual(res.code, 0);
    assert.match(res.out, /the quote for one_place/);
    assert.equal(fs.existsSync(path.join(repo, '.planning/ledger/T1.package.yaml')), false);
  });

  test('a verdict nobody asked for, or without a review file', () => {
    open();
    next();
    assert.match(verdict({ outcome: 'pass', cases: [CASE] }).out, /no review of T1 is open/);
    code(GOOD);
    handIn();
    const early = verdict({ outcome: 'pass', cases: [CASE] });
    assert.notEqual(early.code, 0);
    assert.match(early.out, /write the review file first/);
    assert.match(verdict({ outcome: 'question', reason: 'which file?' }).out, /ask the agent that started you/);
  });

  test('wrong arguments and an unprepared repository', () => {
    for (const args of [['open'], ['open', 'work.json'], ['next'], ['next', 'T1', '--done'], ['verdict', 'T1'], ['next', 'T1', '--force']]) {
      const res = bm(args);
      assert.equal(res.code, 1, args.join(' '));
      assert.match(res.out, /usage:/);
    }
    assert.match(bm(['next', 'T1', '--done', 'nowhere.json']).out, /cannot read nowhere\.json/);
    fs.rmSync(path.join(repo, '.planning/orch'), { recursive: true });
    assert.match(bm(['next', 'T1']).out, /bm init/);
  });
});
