/**
 * The engine that turns judgments into an open package, for bm_next and `bm open`.
 *
 * The caller says what only a mind can: the goal, the answers to the risk questions, which files
 * may change, what will be claimed. The Orchestrator writes it in a plan (plan.ts), a client gives
 * it as JSON. open_package.py fills in every fact and writes the package file; this file closes a
 * replaced package's workers and writes the first ledger section.
 */

import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import type { Caller } from "./caller.ts";
import { packageLedger } from "./ledger-update.ts";
import { readRequest, saveRequest } from "./request.ts";
import { closeOwn, readDispatches } from "./lanes.ts";
import type { Dispatch, LaneName, Sighting } from "./lanes.ts";
import type { Route } from "./next-step.ts";

export interface OpenRequest {
  cwd: string;
  /** Where reports go; a setting of the machine, not a judgment. */
  reportDir: string;
  /** Every message the human typed. */
  words: string[];
  /** The package this one corrects: its fields are copied and its branch is continued. */
  replaces?: string;
  risk_answers?: Record<string, { answer: string; quote?: string }>;
  specs?: string[];
  /** Read from a plan: the lines there that make no sense. The plan is refused with all its problems at once. */
  from_plan?: string[];
  /** The judgments, as open_package.py lists them. */
  [judgment: string]: unknown;
}

export interface OpenDeps {
  /** Who asks: the answers name its commands. */
  caller: Caller;
  /** Run open_package.py with this request. */
  run(request: string): Promise<{ code: number; stdout: string; stderr: string }>;
  see(worker: Dispatch): Promise<Sighting>;
}

/** What open_package.py prints. */
interface Opened {
  id: string;
  branch: string;
  base: string;
  commit: string;
  report: string;
  route: Route;
  reason: string;
  checks: string[];
  checks_from: string | null;
  replaces: string | null;
  changed: string[];
  notes: string[];
}

/** open_package.py's exit code when only another text in the plan can help. */
const PLAN_REFUSED = 3;

export class PlanRefused extends Error {}

export async function openPackage({ cwd, reportDir, words, ...judgments }: OpenRequest, deps: OpenDeps): Promise<{ id: string; route: Route; text: string }> {
  const { replaces } = judgments;
  if (replaces) await refuseLiveWorkers(cwd, replaces, deps);
  const unproven = unprovenAnswers(cwd, [...words, ...((replaces && readRequest(cwd, replaces)) || [])], judgments);
  // In a plan the quote is typed by hand. A "no" is the safe reading, since it can only raise the risk.
  if (judgments.from_plan) for (const name of unproven) judgments.risk_answers = { ...judgments.risk_answers, [name]: { answer: "no" } };
  else if (unproven.length > 0) throw refused(unproven.map((name) => `risk_answers: the quote for ${name} ${NOT_THERE}. Copy one short piece word for word, or answer no`));
  const res = await deps.run(JSON.stringify({ ...judgments, report_dir: reportDir }));
  if (res.code !== 0) {
    const problems = (res.stderr || res.stdout).trim().split("\n").map((l) => l.replace(/^open_package: /, ""));
    throw refused(problems, res.code === PLAN_REFUSED ? PlanRefused : Error);
  }
  const pkg: Opened = JSON.parse(res.stdout);
  if (replaces) closeOwn(cwd, replaces);
  const facts = [`route: ${pkg.route} (${pkg.reason})`, `base: ${pkg.base} at ${pkg.commit}`, `branch: ${pkg.branch}`];
  if (pkg.replaces) facts.push(`replaces: ${pkg.replaces}`, `changed: ${pkg.changed.join(", ") || "nothing"}`);
  packageLedger(cwd, pkg.id).append("READY", facts.join("\n"));
  saveRequest(cwd, pkg.id, words, replaces);
  if (judgments.from_plan) pkg.notes.push(...unproven.map((name) => `${name} counts as no: its quote ${NOT_THERE}`));
  return { id: pkg.id, route: pkg.route, text: describe(pkg) };
}

function refused(problems: string[], Kind: typeof Error = Error): Error {
  return new Kind(`no package was opened:\n${problems.map((p) => `  - ${p}`).join("\n")}`);
}

/** The answers that together give low risk, so nobody else looks at the work (SIMPLE in risk_answers.py). */
const SIMPLE = ["exact_result", "one_place"];
const NOT_THERE = "is not in the human's messages or a cited spec";

const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/** A task counts as simple only on words that are really there: in a message of the human or in a cited spec. */
function unprovenAnswers(cwd: string, words: string[], { risk_answers = {}, specs = [], from_plan }: Pick<OpenRequest, "risk_answers" | "specs" | "from_plan">): string[] {
  const files = specs.map((ref) => join(cwd, ref.split("#")[0])).filter((path) => existsSync(path));
  const sources = [...words, ...files.map((path) => readFileSync(path, "utf8"))].map((text) => ` ${plain(text)} `);
  return SIMPLE.filter((name) => {
    const { answer, quote = "" } = risk_answers[name] ?? { answer: "no" };
    if (answer !== "yes") return false;
    // Outside a plan, open_package.py refuses a yes without a quote.
    if (!quote.trim()) return Boolean(from_plan);
    return !sources.some((text) => text.includes(` ${plain(quote)} `));
  });
}

/** Two packages must not write the same work. */
async function refuseLiveWorkers(cwd: string, id: string, deps: OpenDeps): Promise<void> {
  const workers = Object.entries(readDispatches(cwd, id)) as [LaneName, Dispatch][];
  for (const [work, worker] of workers) {
    if (worker.own || worker.void) continue;
    // It started this reviewer itself, and a reviewer writes no code.
    if (deps.caller.writesCode && work === "review") continue;
    if ((await deps.see(worker)).agent !== "gone") {
      throw new Error(`${worker.agent} is still there for ${id}. ${deps.caller.stopFirst(id, worker.agent)}.`);
    }
  }
}

function describe(pkg: Opened): string {
  const lines = [
    `${pkg.id} is open: branch ${pkg.branch} from ${pkg.base}, ${pkg.route} (${pkg.reason}).`,
    `checks${pkg.checks_from ? ` (the same as ${pkg.checks_from})` : ""}: ${pkg.checks.join("; ") || "none, no command of the repository concerns these files"}`,
    ...pkg.notes.map((note) => `note: ${note}`),
  ];
  if (pkg.replaces) lines.push(`It replaces ${pkg.replaces}, which is closed; the work done there goes along.`);
  return lines.join("\n");
}
