/**
 * The finish step: everything between "the worker reported" and "the package is merged",
 * in one call. The Orchestrator used to drive each check, ledger section and merge itself,
 * and each step refused until the one before it had been written in the right form.
 *
 * This only puts the steps in order. The rules stay with their owners: the helpers
 * (check_report.py, review_snapshot.py, record_review.py, merge_package.py) decide, and
 * ledgerUpdate writes. It stops at the first thing that needs a decision and says what:
 *
 *   handoff check -> review verdict (medium and high risk) -> ACCEPTED -> human approval
 *   -> merge -> INTEGRATED
 *
 * merge_package.py --status says which check is missing and whether the merge already happened,
 * so checks are not run twice and a merge is never repeated.
 */

import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fixLoop, ledgerUpdate } from "./ledger-update.ts";

export type FinishStep = "status" | "handoff" | "compareReview" | "recordReview" | "merge";

export type FinishOutcome =
  | "integrated"
  | "handoff_failed"
  | "needs_review"
  | "review_failed"
  | "needs_approval"
  | "merge_failed"
  | "blocked";

export interface FinishRequest {
  cwd: string;
  id: string;
  /** The human's own words that approve this merge. Without them the package waits. */
  mergeApproval?: string;
}

export interface FinishDeps {
  /** Run one helper for this package and return its raw result. */
  run(step: FinishStep, args?: string[]): Promise<{ code: number; stdout: string; stderr: string }>;
  /** The last review dispatched for this package, or null. */
  lastReview(): { snapshot: string; reviewFile: string } | null;
}

export interface FinishResult {
  outcome: FinishOutcome;
  text: string;
}

/** What `merge_package.py --status` prints. */
interface Status {
  state: string | null;
  authorized: boolean;
  scope: string;
  head: string | null;
  /** The check the merge would still refuse on. */
  missing: "handoff" | "route" | "review" | null;
  /** The commit of an earlier merge of this branch head, when one was made. */
  merged: string | null;
  review: string | null;
  route: string | null;
  reason: string;
  report: string;
}

const output = (r: { stdout: string; stderr: string }) => (r.stdout + r.stderr).trim();
const ACCEPTED_STATES = ["ACCEPTED", "AWAITING_INTEGRATION"];
const STOPPED_STATES = ["BLOCKED", "ESCALATED"];

export async function finishPackage(request: FinishRequest, deps: FinishDeps): Promise<FinishResult> {
  const { cwd, id } = request;
  const check = checker(deps);
  const ledger = packageLedger(cwd, id);
  const readStatus = async (): Promise<Status> => {
    const res = await deps.run("status");
    if (res.code !== 0) throw new Error(output(res) || `no status for package ${id}`);
    return JSON.parse(res.stdout);
  };

  let status = await readStatus();
  if (status.state === "INTEGRATED") return { outcome: "integrated", text: `${id} is already integrated.` };
  if (STOPPED_STATES.includes(status.state ?? "")) {
    return {
      outcome: "blocked",
      text: `${id} is ${status.state} in the ledger. Settle that first, then append the state it is in now with ledger_update.`,
    };
  }

  // A crash between the merge and its ledger section: only the record is left to write.
  if (status.merged) return integrated(status.scope, status.merged);

  if (status.missing === "handoff") {
    const res = await check("handoff", ledger.fixLoop().cycles > 0 ? ["--re-review"] : []);
    if (res.code !== 0) {
      const failed = output(res).split("\n").filter((l) => !l.startsWith("ok "));
      return { outcome: "handoff_failed", text: `${failed.join("\n")}\nNEXT: hand this back to the executor, then call orch_finish again.` };
    }
    // The handoff check is recorded now, so read what is still missing.
    status = await readStatus();
  }

  if (status.missing === "review") {
    const problem = await settleReview(status, deps.lastReview(), check);
    if (problem) return problem;
    status = await readStatus();
  }
  if (status.missing === "route") return { outcome: "blocked", text: `cannot tell the route of ${id}: ${status.reason}` };
  if (status.missing) return { outcome: "blocked", text: `the ${status.missing} check of ${id} passed but is not recorded at ${status.head}.` };

  const loopOpen = ledger.fixLoop().open;
  if (loopOpen || !ACCEPTED_STATES.includes(status.state ?? "")) {
    if (loopOpen) ledger.append("Loop stopped", "reason: completed");
    const review = status.review ?? "not needed";
    ledger.append(
      "ACCEPTED",
      `route: ${status.route} (${status.reason})\ncommit: ${status.head}\nhandoff check: ready\nreview: ${review}\nreport: ${status.report}`,
    );
  }

  if (!status.authorized) {
    const approval = (request.mergeApproval ?? "").replace(/\s+/g, " ").trim();
    if (!approval) {
      if (status.state !== "AWAITING_INTEGRATION") ledger.append("AWAITING_INTEGRATION", `scope: ${status.scope}`);
      return {
        outcome: "needs_approval",
        text: `${id} is accepted and waits for the human to approve the merge ${status.scope}. NEXT: ask, then call orch_finish with mergeApproval set to their words.`,
      };
    }
    ledger.append("Merge authorized", `scope: ${status.scope}\nhuman: ${approval}`);
  }

  const merged = await deps.run("merge");
  if (merged.code !== 0) return { outcome: "merge_failed", text: output(merged) };
  const commit = /COMMIT=(\S+)/.exec(merged.stdout)?.[1];
  return integrated(status.scope, commit);

  function integrated(scope: string, commit?: string): FinishResult {
    ledger.append("INTEGRATED", `scope: ${scope}${commit ? `\ncommit: ${commit}` : ""}`);
    return { outcome: "integrated", text: `${id} is merged (${scope}${commit ? `, ${commit}` : ""}) and recorded as INTEGRATED.` };
  }
}

/** The checks exit 1 for "no" and 2 when they could not run at all, which says nothing about the package. */
function checker(deps: FinishDeps): FinishDeps["run"] {
  return async (step, args) => {
    const res = await deps.run(step, args);
    if (res.code !== 0 && res.code !== 1) throw new Error(output(res) || `${step} exited ${res.code}`);
    return res;
  };
}

/** Null when a PASS review is now recorded at the branch head; otherwise why not. */
async function settleReview(status: Status, review: ReturnType<FinishDeps["lastReview"]>, check: FinishDeps["run"]): Promise<FinishResult | null> {
  const failed = {
    outcome: "review_failed" as const,
    text: "the review is FAIL. NEXT: record a 'Fix cycle <n>' section with the blocking findings and dispatch the fix.",
  };
  const missing = (why: string) => ({
    outcome: "needs_review" as const,
    text: `route is ${status.route} (${status.reason}) and ${why}. NEXT: dispatch a reviewer for this package, then call orch_finish again.`,
  });
  if (status.review === "FAIL") return failed;
  if (!review) return missing("no review was dispatched");

  // A verdict counts only for the tree the reviewer saw, so that is proved first.
  const compared = await check("compareReview", [review.snapshot]);
  if (compared.code !== 0) return missing(`the last review does not count, because the tree changed since it started:\n${output(compared)}`);
  const recorded = await check("recordReview", [review.reviewFile]);
  if (recorded.code !== 0) return missing(`the last review gave no verdict: ${output(recorded)}`);
  return output(recorded).includes("record_review: PASS") ? null : failed;
}

function packageLedger(cwd: string, id: string) {
  const file = `${id}.md`;
  const path = join(cwd, ".planning", "ledger", file);
  return {
    fixLoop: () => fixLoop(existsSync(path) ? readFileSync(path, "utf8") : ""),
    append(heading: string, body: string) {
      if (!existsSync(path)) ledgerUpdate({ cwd, operation: "create", file, body: `# ${id}` });
      ledgerUpdate({ cwd, operation: "append", file, heading, body });
    },
  };
}
