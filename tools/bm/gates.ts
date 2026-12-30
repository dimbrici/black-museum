// `bm findings` lists what every review said about the plan. `bm open`, `bm next` and `bm verdict`: the gates for an agent that works without the
// orchestrator. The client plans, writes the code and starts its own reviewer; the engine that
// bm_open and bm_next use sets the risk, runs the checks and merges.
//
// The record is the orchestrator's own (.planning/ledger, and the state folder of the
// repository), so either can go on where the other stopped.

import { spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { briefPlan } from '../../pi-extensions/lib/built-brief.mjs';
import { CLIENT } from '../../pi-extensions/lib/caller.ts';
import { readDispatches, type Assignment, type Dispatch } from '../../pi-extensions/lib/lanes.ts';
import { repoRoot } from '../../pi-extensions/lib/orch-home.mjs';
import { checkReport, freshResult, isVerdict, resultPathFor, writeResult } from '../../pi-extensions/lib/orch-report.mjs';
import { CHECKS_MS, continuePackage, openWork, prepareReview, recordVerdict, type Hands, type Helper } from '../../pi-extensions/lib/package-commands.ts';
import { BmError } from './util.ts';

export const GATE_USAGE = [
  '  bm open    <work.json> --request <file>',
  '  bm next    <id> [--done <shown.json>] [--approved <words>]',
  '  bm verdict <id> <result.json>',
  '  bm findings',
];

const GATE_VERBS = ['open', 'next', 'verdict', 'findings'] as const;
export type GateVerb = (typeof GATE_VERBS)[number];
type Print = (line: string) => void;

export const isGateVerb = (verb: string | undefined): verb is GateVerb => GATE_VERBS.includes(verb as GateVerb);

const ROLES = '.planning/orch/roles';
const HELPER_MS = 60_000;
const MAX_OUTPUT_BYTES = 64 * 1024 * 1024;

export async function runGate(verb: GateVerb, args: string[], print: Print): Promise<number> {
  const run = parse(verb, args);
  const cwd = repoRoot(process.cwd());
  if (!fs.existsSync(path.join(cwd, ROLES))) {
    throw new BmError('prerequisite', `${cwd} is not set up for bm. Go to the root of the repository, or run \`bm init\` there first`);
  }
  try {
    print(await run(cwd));
    return 0;
  } catch (error) {
    // The engine says no by throwing, and says what to change.
    if (error instanceof BmError) throw error;
    throw new BmError('guard', error instanceof Error ? error.message : String(error));
  }
}

function parse(verb: GateVerb, args: string[]): (cwd: string) => Promise<string> {
  const flags = { open: ['--request'], next: ['--done', '--approved'], verdict: [], findings: [] }[verb] as string[];
  const given: Record<string, string> = {};
  const words: string[] = [];
  for (let i = 0; i < args.length; i += 1) {
    if (!args[i].startsWith('--')) words.push(args[i]);
    else if (!flags.includes(args[i])) throw new BmError('usage', `unknown option ${JSON.stringify(args[i])} for ${verb}`);
    else if (args[i + 1] === undefined) throw new BmError('usage', `${args[i]} needs a value`);
    else given[args[i]] = args[(i += 1)];
  }
  const wanted = { open: ['the work file'], next: ['the package id'], verdict: ['the package id', 'the result file'], findings: [] }[verb];
  if (words.length !== wanted.length) throw new BmError('usage', `${verb} needs ${wanted.join(' and ') || 'nothing after it'}`);
  const [first, second] = words;
  if (verb === 'findings') return findings;
  if (verb === 'verdict') return (cwd) => verdict(cwd, first, readJson(second));
  if (verb === 'next') {
    const { '--done': done, '--approved': mergeApproval } = given;
    return (cwd) => next(cwd, first, mergeApproval, done === undefined ? undefined : (readJson(done) as Record<string, string>));
  }
  const request = given['--request'];
  if (request === undefined) throw new BmError('usage', "open needs --request, a file with the human's own words");
  return (cwd) => open(cwd, readJson(first), readText(request));
}

function readText(file: string): string {
  try {
    return fs.readFileSync(file, 'utf8');
  } catch (error) {
    throw new BmError('usage', `cannot read ${file}: ${(error as Error).message}`);
  }
}

function readJson(file: string): Record<string, unknown> {
  const text = readText(file);
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (error) {
    throw new BmError('usage', `${file} is not JSON: ${(error as Error).message}`);
  }
  if (value === null || typeof value !== 'object' || Array.isArray(value)) throw new BmError('usage', `${file} must hold a JSON object`);
  return value as Record<string, unknown>;
}

async function open(cwd: string, work: Record<string, unknown>, request: string): Promise<string> {
  return (await openWork(cwd, [request], work, hands(cwd))).text;
}

async function next(cwd: string, id: string, mergeApproval?: string, shown?: Record<string, string>): Promise<string> {
  const { outcome, text } = await continuePackage({ cwd, id, mergeApproval, shown }, hands(cwd));
  return `${outcome}: ${text}`;
}

/** What the reviews of every package said about its plan. */
async function findings(cwd: string): Promise<string> {
  const res = await helperIn(cwd)('plan_findings.py', []);
  if (res.code !== 0) throw new Error(res.stderr.trim());
  return (res.stderr + res.stdout).trim();
}

/** What orch_report does for a reviewer in Pi: run its cases, and take the verdict they bear out. */
async function verdict(cwd: string, id: string, given: Record<string, unknown>): Promise<string> {
  const review = readDispatches(cwd, id).review;
  if (!review || review.void) throw new Error(`no review of ${id} is open; \`bm next ${id}\` opens one when it is due`);
  const resultPath = resultPathFor(path.resolve(cwd, review.report));
  const before = freshResult(resultPath, review.armedAt)?.result.outcome;
  if (before && isVerdict('review', before)) throw new Error(`the verdict of this review is already in: ${before}`);
  if (given.outcome === 'question') throw new Error('a verdict is pass, fail or insufficient. For a question, ask the agent that started you');
  if (!fs.existsSync(path.resolve(cwd, review.report))) throw new Error(`write the review file first: ${review.report}`);
  const checked = checkReport('review', given as { outcome: string }, { reportExists: true });
  if (!checked.ok) throw new Error(checked.problem);
  const result = { ...checked.result, by: 'bm verdict' };
  const judges = isVerdict('review', given.outcome);
  if (judges) {
    const cases = await helperIn(cwd)('review_cases.py', [id, review.report, JSON.stringify(result)], CHECKS_MS);
    if (cases.code !== 0) throw new Error(`your cases do not bear out this verdict.\n${(cases.stdout + cases.stderr).trim()}`);
  }
  writeResult(resultPath, result);
  const uncounted = judges ? await recordVerdict(cwd, id, review, String(given.outcome), helperIn(cwd)) : null;
  if (uncounted) return `Your verdict does not count, because ${uncounted}\nYou are done; \`bm next ${id}\` opens a new review.`;
  return `The verdict on ${id} is in: ${String(given.outcome)}. You are done.`;
}

const helperIn = (cwd: string): Helper => async (script, args, timeout = HELPER_MS, before = []) => {
  const res = spawnSync('python3', [path.join(cwd, ROLES, script), ...before, cwd, ...args], { encoding: 'utf8', timeout, maxBuffer: MAX_OUTPUT_BYTES });
  if (res.error) throw new Error(`${script} did not run: ${res.error.message}`);
  return { code: res.status ?? 2, stdout: res.stdout, stderr: res.stderr };
};

/** Whether any brief was written for this report: `.brief.md`, or `.fix1.brief.md` and `.merge.brief.md` (built-brief.mjs). */
function hasBrief(report: string): boolean {
  const stem = `${path.basename(report, '.md')}.`;
  // Exact, because the id of another package can start with this one and a dot.
  const kinds = /^((fix\d+|merge)\.)?brief\.md$/;
  const dir = path.dirname(report);
  return fs.existsSync(dir) && fs.readdirSync(dir).some((name) => name.startsWith(stem) && kinds.test(name.slice(stem.length)));
}

function hands(cwd: string): Hands {
  const helper = helperIn(cwd);
  return {
    caller: CLIENT,
    helper,
    // A worker is not ours to see, only its result file. Without a brief, starting it was cut off.
    see: async (worker: Dispatch) => ({
      agent: worker.own ? 'own' : hasBrief(path.resolve(cwd, worker.report)) ? 'unknown' : 'gone',
      result: freshResult(resultPathFor(path.resolve(cwd, worker.report)), worker.armedAt)?.result ?? null,
    }),
    start: (id, assignment) => briefReviewer(cwd, id, assignment, helper),
    tell: async (worker) => {
      throw new Error(`${worker.agent} was started by the orchestrator, so only the orchestrator can prompt it`);
    },
  };
}

/** The client starts the reviewer itself, so all there is to do is to record the tree and write the brief. */
async function briefReviewer(cwd: string, id: string, { task, report, findings }: Assignment, helper: Helper): Promise<string> {
  await prepareReview(cwd, id, task, helper);
  const plan = briefPlan({ role: 'reviewer', package: id, reportPath: report, findings, client: true });
  if (!('args' in plan)) throw new Error(`no brief can be built for ${task}`);
  const built = await helper('build_brief.py', plan.args);
  if (built.code !== 0) throw new Error((built.stderr || built.stdout).trim());
  return `The checks passed. Now someone else reviews the change; the brief is ${plan.out}`;
}
