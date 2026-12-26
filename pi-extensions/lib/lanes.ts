/**
 * The workers of one package: what they are called, and what became of them.
 *
 * A package has three lanes (read-back, implementation, review). Each keeps the last worker
 * started for it in `.planning/ledger/<ID>.lanes.json`, beside the check records, so a new
 * session can pick a package up. Names and report paths are derived, never asked for.
 */

import { existsSync, readdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Lane, LaneName } from "./next-step.ts";
import { MAX_AGENT_NAME_LEN } from "./orch-hygiene.mjs";

/** What it takes to start one worker, derived from the package. */
export interface Assignment {
  work: LaneName;
  agent: string;
  /** Names the relay, its log and the review snapshot; new for every worker. */
  task: string;
  tabLabel: string;
  report: string;
  fixCycle?: number;
  findings?: string;
  /** The branch was done but did not go together with its base, which is now merged into the folder. */
  takesBase?: boolean;
}

/** The last worker started for a lane. */
export interface Dispatch {
  /** How many workers this lane has had, this one included. */
  n: number;
  agent: string;
  task: string;
  report: string;
  /** The fix cycle it was started in, 0 before the first. */
  cycle: number;
  /** The branch head when it was started, or when the base was merged into its folder. */
  head: string | null;
  /** A result counts only when it was written after this. */
  armedAt: number;
  /** How often the handoff check sent the work back to it. */
  returned: number;
  /** Its result may not be used any more; the lane needs a new worker. */
  void?: boolean;
  /** The base was merged into its folder at `head`, for it to sort out and commit. */
  takesBase?: boolean;
  /** Set when the Orchestrator does this work itself: the folder it works in. */
  own?: string;
}

export type Dispatches = Partial<Record<LaneName, Dispatch>>;

/** What can be seen of a worker now: herdr's word for its state ("gone" when it left, "own" for the Orchestrator itself), and its result. */
export interface Sighting {
  agent: string;
  result: { outcome: string; reason?: string | null } | null;
}

const ROLE_WORD: Record<LaneName, string> = { readback: "readback", implementation: "executor", review: "review" };

/** Outcomes after which the same worker can still go on, once it gets what it needs. */
const RESUMABLE = ["question", "no_report", "blocked", "insufficient"];

export function assign(
  id: string,
  packageReport: string,
  work: LaneName,
  n: number,
  extra: Pick<Assignment, "fixCycle" | "findings" | "takesBase"> = {},
): Assignment {
  const role = `_${ROLE_WORD[work]}${n > 1 ? n : ""}`;
  const name = id.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "");
  const short = name.slice(0, MAX_AGENT_NAME_LEN - role.length).replace(/-+$/, "") || "pkg";
  const stem = packageReport.replace(/\.md$/, "");
  return {
    work,
    agent: `${short}${role}`,
    task: `${id}-${ROLE_WORD[work].toUpperCase()}${n}`,
    tabLabel: `${short} - ${ROLE_WORD[work]}${n > 1 ? ` ${n}` : ""}`,
    // The handoff check reads the package report; every other worker gets a file of its own.
    report: work === "implementation" ? packageReport : `${stem}-${work}${n}.md`,
    ...extra,
  };
}

/** The state of a lane for the package as it is now: at commit `head`, in fix cycle `cycle`. */
export function laneState(
  work: LaneName,
  last: Dispatch | undefined,
  seen: Sighting | undefined,
  now: { head: string | null; cycle: number },
): Lane {
  if (!last || !seen || last.void) return { state: "absent" };
  if (work === "implementation" && last.cycle < now.cycle) return { state: "absent" };
  const { agent, result } = seen;
  const resumable = !result || RESUMABLE.includes(result.outcome);
  if (resumable && (agent === "working" || (!result && agent !== "gone"))) return { state: "running" };
  if (work === "review" && last.head !== now.head) return { state: "absent" };
  if (!result || (resumable && agent === "gone")) return { state: "lost" };
  return { state: "reported", outcome: result.outcome, ...(result.reason ? { reason: result.reason } : {}) };
}

const SUFFIX = ".lanes.json";
const ledgerDir = (cwd: string) => join(cwd, ".planning", "ledger");
const lanesPath = (cwd: string, id: string) => join(ledgerDir(cwd), `${id}${SUFFIX}`);

export function readDispatches(cwd: string, id: string): Dispatches {
  const path = lanesPath(cwd, id);
  if (!existsSync(path)) return {};
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (cause) {
    // Reading it as "no workers yet" would start a second one beside a live one.
    throw new Error(`cannot read ${path}: ${(cause as Error).message}. Move it away only after checking with herdr that no worker of ${id} is alive.`);
  }
}

export function writeDispatch(cwd: string, id: string, work: LaneName, dispatch: Dispatch): void {
  const path = lanesPath(cwd, id);
  const temp = `${path}.${process.pid}.tmp`;
  writeFileSync(temp, `${JSON.stringify({ ...readDispatches(cwd, id), [work]: dispatch }, null, 2)}\n`, "utf8");
  renameSync(temp, path);
}

/** The Orchestrator's open work on this package, if it does the work itself. */
export function ownWork(workers: Dispatches): Dispatch | undefined {
  const last = workers.implementation;
  return last?.own && !last.void ? last : undefined;
}

/** End the Orchestrator's own work on a package: nothing may be edited in its folder any more. */
export function closeOwn(cwd: string, id: string): void {
  const own = ownWork(readDispatches(cwd, id));
  if (own) writeDispatch(cwd, id, "implementation", { ...own, void: true });
}

/** The folders the Orchestrator may edit now: one per package it does itself. */
export function ownFolders(cwd: string): string[] {
  if (!existsSync(ledgerDir(cwd))) return [];
  return readdirSync(ledgerDir(cwd))
    .filter((name) => name.endsWith(SUFFIX))
    .map((name) => ownWork(readDispatches(cwd, name.slice(0, -SUFFIX.length)))?.own)
    .filter((folder) => folder !== undefined);
}
