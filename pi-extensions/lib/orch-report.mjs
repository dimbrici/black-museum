// The worker's result: what an orchestrated worker hands back when it finishes.
//
// A worker that stops is done, and code decides what that means. For implementation work the
// tree says it: a written report and committed work are `ready`. For a plan or a decision the
// written report is `done`. Neither needs a tool call. What code cannot know is a judgment: a review's verdict, a question, "I am blocked". Those the
// worker gives with the `orch_report` tool, and a stop without one is never read as a pass.
//
// Either way the result is written to `<report>.result.json`, which the relay and the
// handoff and review checks read.
//
// Node built-ins only, so the rules can be tested without loading the pi runtime.

import { mkdirSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

export const RESULT_SUFFIX = ".result.json";

/** What a worker was dispatched to do. orch_dispatch passes it as `--orch-kind`. */
export const KINDS = Object.freeze(["implementation", "review", "goldfish", "other"]);

/**
 * The outcomes each kind may have. One table, so an outcome can't land on the wrong kind.
 * Every kind may also ask a `question`: the run ends, the worker stays in its pane, and the
 * Orchestrator answers with a prompt; the worker then reports again.
 */
export const OUTCOMES = Object.freeze({
  implementation: Object.freeze(["ready", "blocked", "brief_rejected", "question"]),
  review: Object.freeze(["pass", "fail", "insufficient", "question"]),
  goldfish: Object.freeze(["done", "timeout"]),
  other: Object.freeze(["done", "blocked", "question"]),
});

/** What a stop with finished work counts as, for the kinds where code can tell. */
const FINISHED = Object.freeze({ implementation: "ready", other: "done" });

/** The outcomes a worker may give itself: the judgments. FINISHED and `no_report` come only from judgeStop, `timeout` from the clock. */
export const TOOL_OUTCOMES = Object.freeze(
  Object.fromEntries(KINDS.map((kind) => [kind, Object.freeze(OUTCOMES[kind].filter((o) => o !== FINISHED[kind] && o !== "timeout"))])),
);

/** Outcomes that need a reason; for a question, the reason is the question. */
const NEEDS_REASON = new Set(["blocked", "brief_rejected", "insufficient", "question"]);

/** A review's pass or fail counts only when its cases bear it out (review_cases.py). */
export const isVerdict = (kind, outcome) => kind === "review" && (outcome === "pass" || outcome === "fail");

/** Outcomes that leave the lane open: the worker is waiting for an answer, or never reported. */
export const OPEN_OUTCOMES = Object.freeze(["question", "no_report"]);

/** The result file sits beside the report, so one path names both. */
export function resultPathFor(reportPath) {
  return `${reportPath}${RESULT_SUFFIX}`;
}

/** The report file corresponding to a result path, or "" if it does not end with RESULT_SUFFIX. */
export function reportPathFor(resultPath) {
  return typeof resultPath === "string" && resultPath.endsWith(RESULT_SUFFIX)
    ? resultPath.slice(0, -RESULT_SUFFIX.length)
    : "";
}

/**
 * Decide whether a worker's `orch_report` call can be accepted.
 *
 * @param {string} kind one of KINDS
 * @param {{outcome: string, reason?: string, summary?: string, cases?: object[], findings?: object[]}} params the tool arguments
 * @param {{reportExists: boolean}} facts read from disk
 * @returns {{ok: true, result: object} | {ok: false, problem: string}}
 */
export function checkReport(kind, params, facts) {
  const allowed = TOOL_OUTCOMES[kind];
  if (!allowed) return { ok: false, problem: `unknown worker kind '${kind}'; expected one of ${KINDS.join(", ")}` };
  const outcome = params.outcome;
  if (!allowed.includes(outcome)) {
    return { ok: false, problem: `outcome must be one of ${allowed.join(", ")} for ${kind} work, not '${outcome}'` };
  }
  // A goldfish writes no file: its findings are all it has to say.
  if (outcome !== "question" && kind !== "goldfish" && !facts.reportExists) {
    return { ok: false, problem: "the report file does not exist; write the report first, then call orch_report" };
  }
  const reason = params.reason?.trim() || null;
  if (NEEDS_REASON.has(outcome) && !reason) {
    return { ok: false, problem: outcome === "question" ? "outcome question needs the question, in reason" : `outcome ${outcome} needs a reason` };
  }

  return {
    ok: true,
    result: {
      kind, outcome, head_sha: null, reason, summary: params.summary?.trim() ?? "", by: "orch_report",
      ...(isVerdict(kind, outcome) ? { cases: params.cases ?? [] } : {}),
      ...(kind === "goldfish" ? { findings: params.findings ?? [] } : {}),
    },
  };
}

/**
 * What a stop without a result means. The first time something is missing the worker is told
 * what, and goes on; the second time the stop is recorded as it is, for the Orchestrator.
 *
 * @param {string} kind one of KINDS
 * @param {{report: string, reportExists: boolean, head: string | null, dirty: string[] | null,
 *          changed: boolean, finalText: string}} facts read from disk and git; `dirty` is null when
 *          git cannot tell, `changed` says there is work newer than the last prompt
 * @param {boolean} reminded whether the worker was already told since that prompt
 * @returns {{remind: string} | {result: object}}
 */
export function judgeStop(kind, facts, reminded) {
  const finished = FINISHED[kind];
  const missing = finished ? unfinished(kind, facts) : [`no ${TOOL_OUTCOMES[kind].join(", ")} was reported with orch_report`];
  const result = { kind, outcome: finished, head_sha: kind === "implementation" ? facts.head : null, reason: null, summary: facts.finalText.trim(), by: "settle_hook" };
  if (missing.length === 0) return { result };
  if (reminded) return { result: { ...result, outcome: "no_report", head_sha: null, reason: `the worker stopped, but ${missing.join("; ")}` } };
  const next =
    finished
      ? `Finish that and stop; if the work was already complete, say so in the report. If you cannot finish, or need an answer first, call orch_report with the reason and one of: ${TOOL_OUTCOMES[kind].join(", ")}.`
      : "Call orch_report now with your outcome; nobody reads it out of your last message.";
  return { remind: `You stopped, but ${missing.join("; ")}. ${next}` };
}

/** What the work still lacks before anyone can check it. */
function unfinished(kind, { report, reportExists, head, dirty, changed }) {
  const missing = [];
  if (!reportExists) missing.push(`the report ${report} is missing or empty`);
  if (kind === "implementation" && (!head || !dirty)) missing.push("git cannot read the state of your worktree");
  else if (kind === "implementation" && dirty.length > 0) {
    const shown = dirty.slice(0, 10).join(", ");
    missing.push(`the worktree has ${dirty.length} uncommitted or untracked file(s): ${shown}${dirty.length > 10 ? ", ..." : ""}`);
  }
  if (missing.length === 0 && !changed) missing.push("nothing was committed or reported since your last prompt");
  return missing;
}

/** Write a result atomically, stamped with the time, so a reader never sees half a file. */
export function writeResult(path, result, now = new Date()) {
  mkdirSync(dirname(path), { recursive: true });
  const temp = `${path}.${process.pid}.tmp`;
  try {
    writeFileSync(temp, `${JSON.stringify({ ...result, at: now.toISOString() }, null, 2)}\n`, "utf8");
    renameSync(temp, path);
  } catch (error) {
    rmSync(temp, { force: true });
    throw error;
  }
}

/** The result at `path` if its kind and outcome are valid, else null. Never throws. */
export function readResult(path) {
  try {
    const parsed = JSON.parse(readFileSync(path, "utf8"));
    if (!parsed || typeof parsed !== "object") return null;
    const allowed = OUTCOMES[parsed.kind];
    if (!allowed) return null;
    if (parsed.outcome !== "no_report" && !allowed.includes(parsed.outcome)) return null;
    return parsed;
  } catch {
    return null;
  }
}

/**
 * The worker's result at `resultPath` if it was written after the relay was armed, as
 * `{ result, mtimeMs }`, else null. The result comes from the worker's session
 * (lib/orch-report.mjs); this is the only thing that settles a lane. Never throws.
 */
export function freshResult(resultPath, armedAtMs) {
  try {
    const mtimeMs = statSync(resultPath).mtimeMs;
    if (!(mtimeMs > armedAtMs)) return null;
    const result = readResult(resultPath);
    return result ? { result, mtimeMs } : null;
  } catch {
    return null;
  }
}
