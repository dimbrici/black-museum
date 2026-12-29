/**
 * What happens next to a package, decided from its record alone.
 *
 * The Orchestrator used to keep this in its head and pass it back in: which cycle, which
 * findings, whether a review is due. The harness had recorded all of it already. One run sent
 * the same refused dispatch 100 times because the model could not add the cycle number the
 * ledger could have told us.
 *
 * Pure: the caller reads the facts and carries out the step. Every record gives exactly one
 * step, and carrying a step out changes the facts, so asking again after a crash is safe.
 */

export type Route = "low-risk" | "medium-risk" | "high-risk";

/** One kind of worker for this package, as its last dispatch left it. */
export type Lane =
  | { state: "absent" }
  | { state: "running" }
  /** Dispatched, but the worker is gone and left no result. */
  | { state: "lost" }
  /** `outcome` is from the worker's result file (lib/orch-report.mjs). */
  | { state: "reported"; outcome: string; reason?: string };

export interface PackageFacts {
  /** Null when the route cannot be told; `routeReason` then says why. */
  route: Route | null;
  routeReason: string;
  /** The last state section in the ledger. */
  ledgerState: string | null;
  /** The goldfish read this plan, or one it corrects. It has one round, and this only says it is over. */
  planRead: boolean;
  /** Someone was set to write the code, so reading the plan comes too late. */
  codeStarted: boolean;
  /** The package branch's head commit. The next two fields hold only for this commit. */
  head: string | null;
  handoffReady: boolean;
  verdict: "PASS" | "FAIL" | null;
  /** Fix cycles recorded so far, and the commit the last one set out to fix. */
  fixCycles: number;
  fixingHead: string | null;
  merged: boolean;
  mergeAuthorized: boolean;
  /** A fix cycle was recorded and nothing says yet that the loop stopped. */
  loopOpen: boolean;
  /** The fresh reader of a high-risk plan. */
  goldfish: Lane;
  /** The implementation in the current fix cycle; the work of an earlier cycle is "absent". */
  implementation: Lane;
  /** The review of the current head; a review of an older commit is "absent". */
  review: Lane;
}

export type LaneName = "goldfish" | "implementation" | "review";

export type Step =
  | { do: "start"; work: LaneName | "recheck" }
  | { do: "start"; work: "fix"; cycle: number }
  | { do: "wait"; work: LaneName }
  | { do: "answer"; work: LaneName; question: string }
  | { do: "record_goldfish" | "check_handoff" | "record_review" }
  | { do: "accept" | "ask_approval" | "merge" | "record_merge" | "nothing" }
  /** The record allows no step: someone has to choose, and `why` says about what. `work` names a worker that stopped. */
  | { do: "decide"; why: string; work?: LaneName };

const MAX_FIX_CYCLES: Record<Route, number> = { "low-risk": 0, "medium-risk": 1, "high-risk": 1 };
const LANES: LaneName[] = ["goldfish", "implementation", "review"];

const decide = (why: string, work?: LaneName): Step => ({ do: "decide", why, ...(work ? { work } : {}) });

export function nextStep(facts: PackageFacts): Step {
  if (facts.ledgerState === "INTEGRATED") return { do: "nothing" };
  if (facts.merged) return { do: "record_merge" };
  if (facts.ledgerState === "BLOCKED" || facts.ledgerState === "ESCALATED") {
    return decide(`the ledger says ${facts.ledgerState}; settle that, then append the state it is in now with ledger_update`);
  }
  if (!facts.route) return decide(`the route is unknown: ${facts.routeReason}`);
  return (
    openLane(facts) ??
    goldfish(facts) ??
    fix(facts, facts.route) ??
    implementation(facts) ??
    review(facts) ??
    integration(facts)
  );
}

/** A worker that is still busy, or that asked something, comes before anything new. */
function openLane(facts: PackageFacts): Step | null {
  for (const work of LANES) {
    const lane = facts[work];
    if (lane.state === "running") return { do: "wait", work };
    if (lane.state === "reported" && lane.outcome === "question") return { do: "answer", work, question: lane.reason ?? "" };
  }
  return null;
}

/** It cannot say no: whatever became of it is recorded, and the code comes next. */
function goldfish({ route, planRead, codeStarted, goldfish: lane }: PackageFacts): Step | null {
  if (route !== "high-risk" || planRead || codeStarted) return null;
  return lane.state === "absent" ? { do: "start", work: "goldfish" } : { do: "record_goldfish" };
}

function fix({ verdict, fixCycles, fixingHead, head, implementation: lane }: PackageFacts, route: Route): Step | null {
  const limit = MAX_FIX_CYCLES[route];
  const overLimit = () =>
    decide(limit === 0
      ? `the review failed, and the ${route} route has no fix cycle`
      : "the review still fails after one fix. Show the human the findings and let them choose: another try in a new package that replaces this one, a changed request, or stop");
  // A cycle is still open until its worker reports, and its commit is not the one it set out to fix.
  const open = fixCycles > 0 && (lane.state !== "reported" || (verdict === "FAIL" && fixingHead === head));
  if (open) {
    if (fixCycles > limit) return overLimit();
    if (lane.state !== "reported") return { do: "start", work: "fix", cycle: fixCycles };
    if (lane.outcome === "ready") return decide(`fix cycle ${fixCycles} was reported ready with no new commit`, "implementation");
    return stopped("implementation", lane);
  }
  if (verdict !== "FAIL") return null;
  return fixCycles >= limit ? overLimit() : { do: "start", work: "fix", cycle: fixCycles + 1 };
}

function implementation({ implementation: lane, handoffReady }: PackageFacts): Step | null {
  if (lane.state !== "reported") return { do: "start", work: "implementation" };
  if (lane.outcome !== "ready") return stopped("implementation", lane);
  return handoffReady ? null : { do: "check_handoff" };
}

function review({ route, verdict, review: lane, fixCycles }: PackageFacts): Step | null {
  if (route === "low-risk" || verdict === "PASS") return null;
  if (lane.state !== "reported") return { do: "start", work: fixCycles > 0 ? "recheck" : "review" };
  if (lane.outcome === "pass" || lane.outcome === "fail") return { do: "record_review" };
  return stopped("review", lane);
}

function integration({ ledgerState, mergeAuthorized, loopOpen }: PackageFacts): Step {
  if (loopOpen || (ledgerState !== "ACCEPTED" && ledgerState !== "AWAITING_INTEGRATION")) return { do: "accept" };
  return { do: mergeAuthorized ? "merge" : "ask_approval" };
}

function stopped(work: LaneName, lane: { outcome: string; reason?: string }): Step {
  return decide(`the ${work} ended as ${lane.outcome}${lane.reason ? `: ${lane.reason}` : ""}`, work);
}
