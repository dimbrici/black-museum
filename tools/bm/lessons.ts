// `bm lessons` lists what this repository has learned; `bm lessons learn` adds one bug and the
// rule it taught. The store and its rules are in pi-extensions/lib/lessons.ts.

import { spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import { checkLessons, learn, LESSONS_DIR, listLessons, notInLessons } from '../../pi-extensions/lib/lessons.ts';
import { repoRoot } from '../../pi-extensions/lib/orch-home.mjs';
import { BmError } from './util.ts';

export const LESSON_USAGE = ['  bm lessons', '  bm lessons learn <lesson.json>'];

type Print = (line: string) => void;

export function runLessons(args: string[], print: Print): number {
  const cwd = repository();
  if (args.length === 0) return list(cwd, print);
  if (args[0] !== 'learn' || args.length !== 2) throw new BmError('usage', 'use `bm lessons` or `bm lessons learn <lesson.json>`');
  const input = readJson(args[1]);
  // The file names the test; the store holds what is in it.
  if (typeof input.test === 'string' && input.test !== '') input.test = readText(input.test);
  try {
    const { bug, saved, lesson, notes } = learn(cwd, input, new Date().toISOString().slice(0, 10));
    print(`${bug} ${saved ? 'saved' : 'was there'}, linked to ${lesson}. Commit ${LESSONS_DIR}/ to keep it.`);
    for (const note of notes) print(note);
  } catch (error) {
    throw new BmError('guard', (error as Error).message);
  }
  for (const problem of checkLessons(cwd)) print(`WARNING: ${problem}`);
  return 0;
}

/** The top of the repository, also from a subfolder or from a package's own folder. */
function repository(): string {
  const top = spawnSync('git', ['rev-parse', '--show-toplevel'], { encoding: 'utf8' });
  if (top.status !== 0) throw new BmError('prerequisite', `${process.cwd()} is not in a git repository`);
  return repoRoot(top.stdout.trim());
}

function list(cwd: string, print: Print): number {
  const lines = listLessons(cwd);
  for (const line of lines.length > 0 ? lines : ['no lessons yet']) print(line);
  const { waiting, rejected } = notInLessons(cwd);
  if (waiting + rejected > 0) print(`Bugs with no lesson: ${waiting} waiting, ${rejected} kept aside by the judge. See ${LESSONS_DIR}/index.md.`);
  print('Add one with `bm lessons learn <lesson.json>`.');
  for (const problem of checkLessons(cwd)) print(`WARNING: ${problem}`);
  return 0;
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
