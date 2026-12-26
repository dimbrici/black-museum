// Trial verdict for one Harbor trial directory. The rules are also listed in the README.
//
//   not-run     the agent gave no genuine stop signal: killed, timed out, never started,
//               aborted, or ended on a provider error (pi exits 0 on those, Harbor sees nothing)
//   not-graded  the agent stopped genuinely but the check produced no usable 0/1 result
//   pass/fail   otherwise, the check's reward
//
// Shape: parse the two files once at the boundary into TrialEvidence, then decide() is pure.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

export type Verdict = "pass" | "fail" | "not-run" | "not-graded";

/** How the agent run ended, read from pi's JSON event stream (agent/pi.txt). */
export type AgentEnd =
  | { kind: "settled"; stopReason: string | null }
  | { kind: "not-run"; stopReason: string | null; reason: string };

/** What the check produced, read from Harbor's result.json. */
export type Check =
  | { kind: "scored"; reward: 0 | 1 }
  | { kind: "no-result"; why: string; reward: number | null };

export interface TrialEvidence {
  agent: AgentEnd;
  check: Check;
  /** Harbor keeps only the first exception of a trial. */
  exception: string | null;
}

export interface VerdictRecord {
  verdict: Verdict;
  reason: string;
  stopReason: string | null;
  reward: number | null;
  exception: string | null;
}

export function decide({ agent, check, exception }: TrialEvidence): VerdictRecord {
  const base = { stopReason: agent.stopReason, reward: check.reward, exception };
  if (agent.kind === "not-run") return { ...base, verdict: "not-run", reason: agent.reason };
  if (check.kind === "no-result") return { ...base, verdict: "not-graded", reason: check.why };
  if (exception !== null) return { ...base, verdict: "not-graded", reason: `check scored but Harbor recorded ${exception}` };
  return check.reward === 1
    ? { ...base, verdict: "pass", reason: "check passed" }
    : { ...base, verdict: "fail", reason: "check failed" };
}

export function judgeTrial(trialDir: string): VerdictRecord {
  return decide(readTrial(trialDir));
}

/** Judges every trial directory (one with a result.json) in a Harbor job directory. */
export function countVerdicts(
  jobDir: string,
  onTrial?: (trial: string, record: VerdictRecord) => void,
): Record<Verdict, number> {
  const counts: Record<Verdict, number> = { pass: 0, fail: 0, "not-run": 0, "not-graded": 0 };
  for (const entry of readdirSync(jobDir, { withFileTypes: true })) {
    const trialDir = join(jobDir, entry.name);
    if (!entry.isDirectory() || !existsSync(join(trialDir, "result.json"))) continue;
    const record = judgeTrial(trialDir);
    counts[record.verdict]++;
    onTrial?.(entry.name, record);
  }
  return counts;
}

// ---- boundary: raw files -> TrialEvidence ----

export function readTrial(trialDir: string): TrialEvidence {
  const resultPath = join(trialDir, "result.json");
  if (!existsSync(resultPath)) throw new Error(`broken trial record: ${resultPath} is missing`);
  const result = JSON.parse(readFileSync(resultPath, "utf8"));
  const piPath = join(trialDir, "agent", "pi.txt");
  const piText = existsSync(piPath) ? readFileSync(piPath, "utf8") : "";
  return {
    agent: parseAgentEnd(piText),
    check: parseCheck(result),
    exception: result.exception_info?.exception_type ?? null,
  };
}

function parseCheck(result: any): Check {
  const raw = result.verifier_result?.rewards?.reward;
  const reward = typeof raw === "number" ? raw : null;
  if (result.reward_valid !== true) return { kind: "no-result", why: "Harbor marked the reward invalid", reward };
  if (reward === null) return { kind: "no-result", why: "check wrote no reward", reward };
  if (reward !== 0 && reward !== 1) return { kind: "no-result", why: `reward ${reward} is not 0 or 1`, reward };
  return { kind: "scored", reward };
}

const ERROR_STOPS = new Set<string | null>(["error", "aborted"]);

function parseAgentEnd(piText: string): AgentEnd {
  const events = piText.split("\n").flatMap(parseLine);
  const settled = events.findLast((ev) => ev.type === "agent_settled");
  if (!settled) return { kind: "not-run", stopReason: null, reason: "no agent_settled event: killed, timed out or never started" };
  const stopReason = lastStopReason(events);
  if (settled.aborted === true) return { kind: "not-run", stopReason, reason: "agent settled with aborted=true" };
  if (ERROR_STOPS.has(stopReason)) return { kind: "not-run", stopReason, reason: `agent ended on an error: ${retryError(events)}` };
  return { kind: "settled", stopReason };
}

// Only assistant messages carry a stopReason (message_end and turn_end both repeat it).
function lastStopReason(events: any[]): string | null {
  return events.findLast((ev) => ev.message?.stopReason)?.message.stopReason ?? null;
}

// A successful retry carries no finalError, so the fallback covers it.
function retryError(events: any[]): string {
  return events.findLast((ev) => ev.type === "auto_retry_end")?.finalError ?? "stopReason=error";
}

function parseLine(line: string): any[] {
  try {
    return line.trim() ? [JSON.parse(line)] : [];
  } catch {
    return []; // pi's stream is JSON lines; a torn last line from a killed run carries no stop signal
  }
}
