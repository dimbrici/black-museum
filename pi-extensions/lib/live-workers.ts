/**
 * The workers that are out there now, and which of them need the Orchestrator.
 *
 * orch_status, orch_run and orch_sweep look workers up here one by one. orch_wait asks
 * `checkWorkers` about all of them, so that a quiet wait costs no model call.
 */

import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { readAgentGet } from "./herdr-agent.mjs";
import { relayDir, runsDir } from "./orch-home.mjs";
import { OPEN_OUTCOMES } from "./orch-report.mjs";
import { awaitsCommand } from "./run-store.mjs";
import { freshResult } from "./session-turn.mjs";

type Exec = Pick<ExtensionAPI, "exec">;

/**
 * Every command this extension runs is bounded. A herdr that stops answering would
 * otherwise hang the tool call -- and the Orchestrator with it -- indefinitely. Callers
 * with a longer legitimate wait pass their own timeout.
 */
const DEFAULT_EXEC_MS = 60_000;

type RunResult = { stdout: string; stderr: string; code: number };
export type HerdrAgent = {
  name?: string;
  agent_status?: string;
  pane_id?: string;
  cwd?: string;
  agent_session?: { value?: string };
};

export async function sh(pi: Exec, cmd: string, args: string[], timeout?: number): Promise<RunResult> {
  // A command pi kills at the timeout comes back non-zero (128 + signal), never as success.
  const raw: any = await pi.exec(cmd, args, { timeout: timeout ?? DEFAULT_EXEC_MS });
  return {
    stdout: String(raw?.stdout ?? ""),
    stderr: String(raw?.stderr ?? ""),
    code: Number(raw?.code ?? 0),
  };
}

type AgentLookup =
  | { state: "found"; agent: HerdrAgent }
  | { state: "absent" }
  | { state: "unknown"; detail: string };

/**
 * Ask herdr about one agent. Only herdr's own agent_not_found is "absent": a call that
 * timed out or failed is "unknown", never proof that the agent is gone.
 */
export async function agentLookup(pi: Exec, target: string): Promise<AgentLookup> {
  return readAgentGet(await sh(pi, "herdr", ["agent", "get", target]));
}

/** What a generated relay script says about the worker it watches. */
interface RelayEntry {
  script: string;
  task?: string;
  report?: string;
  result?: string;
  armedAt?: number;
  tskId?: string;
  finalDir?: string;
  /** The file the relay leaves once it has reported the end; undefined in scripts from before it did. */
  told?: string;
}

/** The newest generated relay script of every agent, for the repo at `cwd`. A name can be used again. */
export function relayIndex(cwd: string): Record<string, RelayEntry> {
  const index: Record<string, RelayEntry> = {};
  const dir = relayDir(cwd);
  if (!existsSync(dir)) return index;
  for (const name of readdirSync(dir)) {
    if (!name.endsWith("-watch.sh")) continue;
    const script = join(dir, name);
    let text: string;
    try {
      text = readFileSync(script, "utf8");
    } catch {
      continue;
    }
    // Values are written with shellQuote(), which writes a quote inside as '\''; read that back
    // and skip anything that does not match rather than guessing. Accept "KEY='v'"
    // whether it owns its line or sits after a semicolon on a packed line.
    const field = (key: string) => new RegExp(`(?:^|[;\\s])${key}='((?:[^']|'\\\\'')*)'`, "m").exec(text)?.[1].replaceAll("'\\''", "'");
    const agent = field("AGENT");
    if (!agent) continue;
    const rawArmed = field("ARMED_AT");
    const armedAt = rawArmed !== undefined && Number.isFinite(Number(rawArmed)) ? Number(rawArmed) : undefined;
    if ((index[agent]?.armedAt ?? 0) > (armedAt ?? 0)) continue;
    index[agent] = {
      script,
      task: field("TASK"),
      report: field("REPORT"),
      result: field("RESULT"),
      armedAt,
      tskId: field("TSK_ID"),
      finalDir: field("FINAL_DIR"),
      told: field("TOLD"),
    };
  }
  return index;
}

export async function relayAlive(pi: Exec, script: string): Promise<boolean> {
  const result = await sh(pi, "pgrep", ["-f", script]);
  return result.code === 0 && result.stdout.trim().length > 0;
}

/** A working session writes to its file at every step. The tool watchdog calls 30 minutes too long as well. */
const SILENT_MS = 30 * 60_000;

/** Minutes since the session file was last written, when that is too long ago; null otherwise. */
function silentMinutes(sessionFile: string | undefined, now: number): number | null {
  try {
    const quiet = now - statSync(sessionFile!).mtimeMs;
    return quiet > SILENT_MS ? Math.floor(quiet / 60_000) : null;
  } catch {
    return null;
  }
}

/** Idle while its own long command runs is still at work. */
export function isWaitingForCommand(cwd: string, agent: HerdrAgent): boolean {
  return ["idle", "done"].includes(agent.agent_status ?? "") && awaitsCommand(agent.agent_session?.value, runsDir(cwd));
}

/** Something about a worker that the Orchestrator has to know. The same case keeps the same `about`. */
export interface Finding {
  worker: string;
  about: string;
  line: string;
}

/** A worker as the last check saw it: at work, in need of the Orchestrator, or finished with. */
type Seen = "working" | "over" | { about: string; says: string };

const relayStopped: Seen = { about: "relay", says: "is working, but its relay has stopped, so its events will not arrive" };

/** A worker that handed in or left is over once its relay has said so. A relay that still runs is about to. */
async function hasTheOrchestratorHeard(pi: Exec, relay: RelayEntry, what: string): Promise<Seen> {
  if (await relayAlive(pi, relay.script)) return "working";
  if (!relay.told || existsSync(relay.told)) return "over";
  return { about: "untold", says: `${what}, but its relay stopped before it said so` };
}

/** The Orchestrator learned from a tool that this worker is gone, so orch_wait need not say it. */
export function markTold(relay: RelayEntry | undefined): void {
  if (relay?.told) writeFileSync(relay.told, "", "utf8");
}

async function see(pi: Exec, cwd: string, name: string, relay: RelayEntry, now: number): Promise<Seen> {
  const found = await agentLookup(pi, name);
  const result = freshResult(relay.result, relay.armedAt)?.result;
  const handedIn = result !== undefined && !OPEN_OUTCOMES.includes(result.outcome);
  if (found.state === "unknown") {
    const heard = await hasTheOrchestratorHeard(pi, relay, `has handed in (${result?.outcome})`);
    if (handedIn || heard === "over") return heard;
    return { about: "unknown", says: `cannot be checked, herdr did not say how it is: ${found.detail}` };
  }
  if (found.state === "absent") return hasTheOrchestratorHeard(pi, relay, "is gone");
  const { agent } = found;
  const status = agent.agent_status;
  if (handedIn && !["working", "blocked"].includes(status ?? "")) return hasTheOrchestratorHeard(pi, relay, `has handed in (${result.outcome})`);
  if (status === "blocked") return { about: "blocked", says: "is blocked, usually by its provider" };
  if (status === "working" || (!result && isWaitingForCommand(cwd, agent))) {
    const minutes = status === "working" ? silentMinutes(agent.agent_session?.value, now) : null;
    if (minutes !== null) return { about: "silent", says: `says it is working, but its session has not changed for ${minutes} minutes` };
    return (await relayAlive(pi, relay.script)) ? "working" : relayStopped;
  }
  if (result?.outcome === "question") return { about: `question ${result.reason}`, says: `waits for your answer: ${result.reason}` };
  if (result) return { about: "unfinished", says: `stopped without finishing: ${result.reason}` };
  return { about: "idle", says: `is ${status ?? "in an unknown state"} and has not reported` };
}

/** Which workers will not go on by themselves, and how many work normally, so that an event will come. */
export async function checkWorkers(pi: Exec, cwd: string, now = Date.now()): Promise<{ findings: Finding[]; working: number }> {
  const findings: Finding[] = [];
  let working = 0;
  // All at once: a herdr that hangs costs one timeout, not one for every worker there ever was.
  const seenOf = async ([worker, relay]: [string, RelayEntry]) => ({ worker, relay, seen: await see(pi, cwd, worker, relay, now) });
  for (const { worker, relay, seen } of await Promise.all(Object.entries(relayIndex(cwd)).map(seenOf))) {
    if (seen === "working") working += 1;
    else if (seen !== "over") findings.push({ worker, about: `${relay.armedAt} ${seen.about}`, line: `${worker} ${seen.says}` });
  }
  return { findings, working };
}
