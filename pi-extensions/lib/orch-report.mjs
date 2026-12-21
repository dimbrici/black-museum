// The worker's result: what an orchestrated worker hands back when it finishes, and the
// rules for accepting it. The worker calls the `orch_report` tool; this module decides
// whether the call is acceptable and writes `<report>.result.json`. The relay and the
// handoff and review checks read that file, so no model ever has to type a marker line.
//
// Node built-ins only, so the rules can be tested without loading the pi runtime.

import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

export const RESULT_SUFFIX = ".result.json";

/** What a worker was dispatched to do. orch_dispatch passes it as `--orch-kind`. */
export const KINDS = Object.freeze(["implementation", "review", "readback", "other"]);

/**
 * The outcomes each kind may report. One table, so an outcome can't land on the wrong kind.
 * Every kind may also ask a `question`: the run ends, the worker stays in its pane, and the
 * Orchestrator answers with a prompt; the worker then reports again.
 */
export const OUTCOMES = Object.freeze({
  implementation: Object.freeze(["ready", "blocked", "brief_rejected", "question"]),
  review: Object.freeze(["pass", "fail", "insufficient", "question"]),
  readback: Object.freeze(["match", "mismatch", "insufficient", "question"]),
  other: Object.freeze(["done", "blocked", "question"]),
});

/** Every outcome, for the tool's parameter schema. `no_report` is written only by the settle hook. */
export const ALL_OUTCOMES = Object.freeze([...new Set(Object.values(OUTCOMES).flat())]);

/** Outcomes that need a reason; for a question, the reason is the question. */
const NEEDS_REASON = new Set(["blocked", "brief_rejected", "insufficient", "question"]);

/** Outcomes that leave the lane open: the worker is waiting for an answer, or never reported. */
export const OPEN_OUTCOMES = Object.freeze(["question", "no_report"]);

const MIN_SHA = 7;

/**
 * What a clean worktree ignores: the ledger, and the folders Python checks leave behind.
 * framework/helpers/package_file.py holds the same list for the handoff check and the merge.
 */
export const STATUS_PATHSPEC = Object.freeze(["--", ".", ":(exclude).planning", ":(exclude,glob)**/__pycache__/**"]);

/** The message the settle hook adds once when a worker tries to stop without a result. */
export const NUDGE =
  "You stopped without calling orch_report. The Orchestrator only learns that you finished from that tool. " +
  "Call orch_report now with your outcome, or with outcome blocked and a reason if you cannot finish.";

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
 * @param {{outcome: string, head_sha?: string, reason?: string, summary?: string}} params the tool arguments
 * @param {{reportExists: boolean, head: string | null, clean: boolean}} facts read from disk and git
 * @returns {{ok: true, result: object} | {ok: false, problem: string}}
 */
export function checkReport(kind, params, facts) {
  const allowed = OUTCOMES[kind];
  if (!allowed) return { ok: false, problem: `unknown worker kind '${kind}'; expected one of ${KINDS.join(", ")}` };
  const outcome = params.outcome;
  if (!allowed.includes(outcome)) {
    return { ok: false, problem: `outcome must be one of ${allowed.join(", ")} for ${kind} work, not '${outcome}'` };
  }
  if (outcome !== "question" && !facts.reportExists) {
    return { ok: false, problem: "the report file does not exist; write the report first, then call orch_report" };
  }
  const reason = params.reason?.trim() || null;
  if (NEEDS_REASON.has(outcome) && !reason) {
    return { ok: false, problem: outcome === "question" ? "outcome question needs the question, in reason" : `outcome ${outcome} needs a reason` };
  }

  let headSha = null;
  if (kind === "implementation" && outcome === "ready") {
    const given = params.head_sha?.trim() ?? "";
    if (!given) return { ok: false, problem: "a ready implementation needs head_sha, the commit to review" };
    if (given.length < MIN_SHA) return { ok: false, problem: `head_sha needs at least ${MIN_SHA} characters` };
    if (!facts.head || !facts.head.startsWith(given)) {
      return { ok: false, problem: `head_sha ${given} is not HEAD (${facts.head ? facts.head.slice(0, MIN_SHA) : "unknown"}); commit your work and report the new head` };
    }
    if (!facts.clean) return { ok: false, problem: "the worktree has uncommitted or untracked files; commit or remove them first" };
    headSha = facts.head;
  }

  return {
    ok: true,
    result: { kind, outcome, head_sha: headSha, reason, summary: params.summary?.trim() ?? "", by: "orch_report" },
  };
}

/**
 * What the settle hook does when a run is about to stop: nothing once a result is written,
 * one nudge the first time, then record that no result came.
 */
export function settleStep({ reported, nudged }) {
  if (reported) return "none";
  return nudged ? "no_report" : "nudge";
}

/** The result the settle hook writes when the worker never called orch_report. */
export function noReportResult(kind, finalText) {
  return {
    kind,
    outcome: "no_report",
    head_sha: null,
    reason: "the worker stopped without calling orch_report",
    summary: String(finalText ?? "").trim(),
    by: "settle_hook",
  };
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
