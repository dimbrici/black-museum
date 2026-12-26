/**
 * Open a package, and take it further: what orch_open and orch_run do in a Pi session, and
 * `bm open` and `bm next` in a terminal. The caller brings its hands: how to run a helper script
 * and how to look at, start and prompt a worker. Everything else is here, so both do the same.
 */

import { mkdirSync } from "node:fs";
import { join } from "node:path";

import type { Caller } from "./caller.ts";
import type { Assignment, Dispatch, Sighting } from "./lanes.ts";
import { openPackage } from "./open-package.ts";
import { orchHome, relayDir } from "./orch-home.mjs";
import { runPackage } from "./run-package.ts";
import type { HelperStep, RunRequest, RunResult } from "./run-package.ts";

export type HelperResult = { code: number; stdout: string; stderr: string };

/** Run one of the installed Python helpers as `<script> <before...> <repo> <args...>`. */
export type Helper = (script: string, args: string[], timeoutMs?: number, before?: string[]) => Promise<HelperResult>;

export interface Hands {
  caller: Caller;
  helper: Helper;
  /** Look at a worker. Throws when it cannot tell whether the worker is there. */
  see(worker: Dispatch): Promise<Sighting>;
  /** Start a worker for package `id`; returns what to tell the caller about it. */
  start(id: string, assignment: Assignment): Promise<string>;
  /** Send a live worker a prompt, and watch for its next result. */
  tell(worker: Dispatch, message: string): Promise<void>;
}

/** These run the package's checks, regression tests, and the review cases. */
export const CHECKS_MS = 60 * 60_000;
/** The merge runs the checks twice. */
const MERGE_MS = 30 * 60_000;

const snapshotPath = (cwd: string, task: string) => join(relayDir(cwd), `${task}.snapshot.json`);

export function openWork(cwd: string, words: string[], judgments: Record<string, unknown>, hands: Hands): Promise<{ id: string; text: string }> {
  return openPackage(
    { ...judgments, cwd, words, reportDir: join(orchHome(cwd), "reports") },
    { caller: hands.caller, see: hands.see, run: (request) => hands.helper("open_package.py", [request], CHECKS_MS) },
  );
}

export function continuePackage(request: RunRequest, { caller, helper, see, start, tell }: Hands): Promise<RunResult> {
  const { cwd, id } = request;
  const steps: Record<HelperStep, (args: string[]) => Promise<HelperResult>> = {
    status: () => helper("merge_package.py", [id, "--status"]),
    handoff: (args) => helper("check_report.py", [id, ...args], CHECKS_MS),
    compareReview: ([task]) => helper("review_snapshot.py", [id, "compare", snapshotPath(cwd, task)]),
    recordReview: ([reviewFile]) => helper("record_review.py", [id, reviewFile], CHECKS_MS),
    merge: () => helper("merge_package.py", [id], MERGE_MS),
    prepareFolder: () => helper("prepare_worktree.py", [id]),
    ownWork: (args) => helper("own_work.py", [id, ...args]),
  };
  return runPackage(request, { caller, see, tell, run: (step, args = []) => steps[step](args), start: (assignment) => start(id, assignment) });
}

/**
 * A review is tied to a package: its risk decides the family rule, and the tree is
 * recorded now so the engine can prove the reviewer changed nothing. `role` is the reviewer's
 * route in models.yaml, and `instead` says why it is not the usual one.
 */
export async function prepareReview(cwd: string, id: string, task: string, helper: Helper, { role = "reviewer", instead = "" } = {}): Promise<void> {
  const family = await helper("check_family.py", [id, role], undefined, [join(cwd, ".planning/orch/roles/models.yaml")]);
  if (family.code !== 0) throw new Error(`refused: ${(family.stderr || family.stdout).trim()}${instead}`);
  mkdirSync(relayDir(cwd), { recursive: true });
  const taken = await helper("review_snapshot.py", [id, "take", snapshotPath(cwd, task)]);
  if (taken.code !== 0) throw new Error(`refused: could not record the tree before review: ${(taken.stderr || taken.stdout).trim()}`);
}
