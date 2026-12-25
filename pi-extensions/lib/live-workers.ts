/**
 * The workers that are out there now, and which of them need the Orchestrator.
 *
 * orch_status, orch_run and orch_sweep look workers up here one by one. orch_wait asks
 * `needsYou` about all of them, so that a quiet wait costs no model call.
 */

import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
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
}

/** Index the generated relay scripts by the agent they watch, for the repo at `cwd`. */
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
    // Values are written with shellQuote(); read back the simple single-quoted form
    // and skip anything that does not match rather than guessing. Accept "KEY='v'"
    // whether it owns its line or sits after a semicolon on a packed line.
    const field = (key: string) => new RegExp(`(?:^|[;\\s])${key}='([^']*)'`, "m").exec(text)?.[1];
    const agent = field("AGENT");
    if (!agent) continue;
    const rawArmed = field("ARMED_AT");
    const armedAt = rawArmed !== undefined && Number.isFinite(Number(rawArmed)) ? Number(rawArmed) : undefined;
    index[agent] = {
      script,
      task: field("TASK"),
      report: field("REPORT"),
      result: field("RESULT"),
      armedAt,
      tskId: field("TSK_ID"),
      finalDir: field("FINAL_DIR"),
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

/** What is wrong with a worker that has not handed in, in one line; null while it works normally. */
async function trouble(pi: Exec, cwd: string, relay: RelayEntry, agent: HerdrAgent, now: number): Promise<string | null> {
  const result = freshResult(relay.result, relay.armedAt)?.result;
  if (agent.agent_status === "blocked") return "is blocked, usually by its provider";
  if (agent.agent_status === "working" || isWaitingForCommand(cwd, agent)) {
    const minutes = agent.agent_status === "working" ? silentMinutes(agent.agent_session?.value, now) : null;
    if (minutes !== null) return `says it is working, but its session has not changed for ${minutes} minutes`;
    return (await relayAlive(pi, relay.script)) ? null : "is working, but its relay has stopped, so its events will not arrive";
  }
  if (result?.outcome === "question") return `waits for your answer: ${result.reason}`;
  if (result) return `stopped without finishing: ${result.reason}`;
  return `is ${agent.agent_status ?? "in an unknown state"} and has not reported`;
}

/**
 * One line for every worker that will not go on by itself. Empty when all of them work normally;
 * one line that says so when nobody is at work, because then no event will ever come.
 */
export async function needsYou(pi: Exec, cwd: string, now = Date.now()): Promise<string[]> {
  const lines: string[] = [];
  let atWork = 0;
  for (const [name, relay] of Object.entries(relayIndex(cwd))) {
    const result = freshResult(relay.result, relay.armedAt)?.result;
    if (result && !OPEN_OUTCOMES.includes(result.outcome)) continue; // handed in
    const found = await agentLookup(pi, name);
    if (found.state === "unknown") lines.push(`${name}: herdr did not say how it is: ${found.detail}`);
    // A worker that left is reported by its relay; without one the lane was closed before.
    if (found.state !== "found") continue;
    atWork += 1;
    const wrong = await trouble(pi, cwd, relay, found.agent, now);
    if (wrong) lines.push(`${name} ${wrong}`);
  }
  if (atWork === 0 && lines.length === 0) return ["No worker is at work, so no event will come."];
  return lines;
}
