/**
 * The plan a package is opened from: `.planning/ledger/<ID>.plan.md`.
 *
 * bm_open has plan_file.py write it as a form, the Orchestrator fills it in like any other file,
 * and bm_next opens the package from it. The package file is the fixed copy: from then on the plan
 * is history, and the guard keeps it shut.
 */

import { createHash } from "node:crypto";
import { existsSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";

import { PlanRefused } from "./open-package.ts";
import { landing } from "./own-folder.ts";
import { openWork } from "./package-commands.ts";
import type { Hands, HelperResult } from "./package-commands.ts";

const SUFFIX = ".plan.md";
const GUIDE = ".planning/orch/skills/deliver-task/templates/plan-guide.md";
const ledger = (cwd: string) => join(cwd, ".planning", "ledger");
const planPath = (cwd: string, id: string) => join(ledger(cwd), `${id}${SUFFIX}`);
const checksPath = (cwd: string) => join(cwd, ".planning", "orch", "roles", "checks.yaml");
/** The last refusal, and a hash of the text it was about. */
const refusalPath = (cwd: string, id: string) => join(ledger(cwd), `${id}.plan-refused.json`);

/** There is a plan for `id` and no package was opened from it yet. */
export const planWaits = (cwd: string, id: string) => existsSync(planPath(cwd, id)) && !existsSync(join(ledger(cwd), `${id}.package.yaml`));

function answerOf<T>({ code, stdout, stderr }: HelperResult): T {
  if (code !== 0) throw new Error((stderr || stdout).trim().replace(/^plan_file: /gm, ""));
  return JSON.parse(stdout);
}

export async function startPlan(request: { type: string; replaces?: string }, { helper }: Hands): Promise<{ id: string; path: string; text: string }> {
  return answerOf(await helper("plan_file.py", [JSON.stringify(request)], undefined, ["new"]));
}

/** What the guide says about these sections. The form's own notes are gone once the file was written again. */
async function explained(headings: string[], { helper }: Hands): Promise<string> {
  const { stdout } = await helper("plan_file.py", headings, undefined, ["explain"]);
  return stdout.trim();
}

/** Open the package its plan describes. Returns what to tell the Orchestrator about it. */
export async function openFromPlan(cwd: string, id: string, words: string[], hands: Hands): Promise<string> {
  const text = readFileSync(planPath(cwd, id), "utf8");
  // The human's words and the repository's checks count too: either may have changed since.
  const checks = existsSync(checksPath(cwd)) ? readFileSync(checksPath(cwd), "utf8") : "";
  const seen = createHash("sha256").update(JSON.stringify([text, words, checks])).digest("hex");
  const path = join(".planning", "ledger", `${id}${SUFFIX}`);
  const before = existsSync(refusalPath(cwd, id)) ? JSON.parse(readFileSync(refusalPath(cwd, id), "utf8")) : null;
  if (before?.seen === seen) {
    throw new Error(`${path} is the same as when it was refused, so calling again changes nothing. Edit the file first, or tell the human what you cannot answer. It was refused because ${before.said}`);
  }
  const request = answerOf<Record<string, unknown>>(await hands.helper("plan_file.py", [id], undefined, ["read"]));
  try {
    const opened = await openWork(cwd, words, request, hands);
    rmSync(refusalPath(cwd, id), { force: true });
    return opened.text;
  } catch (error) {
    if (!(error instanceof PlanRefused)) throw error;
    writeFileSync(refusalPath(cwd, id), `${JSON.stringify({ seen, said: error.message })}\n`, "utf8");
    const headings = [...new Set([...error.message.matchAll(/## (.+?)(?=[:`]| is empty)/g)].map((found) => found[1]))];
    const guide = headings.length ? `\n\nHow to write what was refused:\n\n${await explained(headings, hands)}\n\nThe whole page, with a filled plan: ${GUIDE}` : "";
    throw new Error(`${error.message}${guide}\n\nCorrect all of this in ${path}, then call bm_next for ${id} again.`);
  }
}

/** True for the plan of a package that is not open yet, which the Orchestrator may edit. */
export function isWaitingPlan(cwd: string, path: string): boolean {
  try {
    const target = landing(resolve(cwd, path));
    if (dirname(target) !== realpathSync(ledger(cwd)) || !target.endsWith(SUFFIX)) return false;
    return planWaits(cwd, basename(target).slice(0, -SUFFIX.length));
  } catch {
    return false;
  }
}
