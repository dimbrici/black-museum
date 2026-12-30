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
  /** The ledger holds a read-back that matched. */
  planChecked: boolean;
  /** The package branch's head commit. The next two fields hold only for this commit. */
  head: string | null;
  handoffReady: boolean;
  verdict: "PASS" | "FAIL" | null;
  /** Fix cycles recorded so far, and the commit the last one set out to fix. */
  fixCycles: number;
  fixingHead: string | null;
  /** Fix cycles of the packages this one replaces. They count toward the route's limit and nothing else. */
  earlierFixCycles: number;
  merged: boolean;
  mergeAuthorized: boolean;
  /** A fix cycle was recorded and nothing says yet that the loop stopped. */
  loopOpen: boolean;
  readback: Lane;
  /** The implementation in the current fix cycle; the work of an earlier cycle is "absent". */
  implementation: Lane;
  /** The review of the current head; a review of an older commit is "absent". */
  review: Lane;
}

export type LaneName = "readback" | "implementation" | "review";

export type Step =
  | { do: "start"; work: LaneName | "recheck" }
  | { do: "start"; work: "fix"; cycle: number }
  | { do: "wait"; work: LaneName }
  | { do: "answer"; work: LaneName; question: string }
  | { do: "record_plan_check" | "check_handoff" | "record_review" }
  | { do: "accept" | "ask_approval" | "merge" | "record_merge" | "nothing" }
  /** The record allows no step: someone has to choose, and `why` says about what. `work` names a worker that stopped. */
  | { do: "decide"; why: string; work?: LaneName };

const MAX_FIX_CYCLES: Record<Route, number> = { "low-risk": 0, "medium-risk": 1, "high-risk": 3 };
const LANES: LaneName[] = ["readback", "implementation", "review"];

const decide = (why: string, work?: LaneName): Step => ({ do: "decide", why, ...(work ? { work } : {}) });

/** The Orchestrator recorded that the package stands still. */
export const isHalted = ({ ledgerState }: PackageFacts) => ledgerState === "BLOCKED" || ledgerState === "ESCALATED";

export function nextStep(facts: PackageFacts): Step {
  if (facts.ledgerState === "INTEGRATED") return { do: "nothing" };
  if (facts.merged) return { do: "record_merge" };
  if (isHalted(facts)) return decide(`the ledger says ${facts.ledgerState}`);
  if (!facts.route) return decide(`the route is unknown: ${facts.routeReason}`);
  return (
    openLane(facts) ??
    planCheck(facts) ??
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

function planCheck({ route, planChecked, readback, implementation: lane, handoffReady, fixCycles }: PackageFacts): Step | null {
  if (route !== "high-risk" || planChecked) return null;
  // A check on the finished code can raise the route. A plan is only worth checking before there is code.
  if (lane.state === "reported" || handoffReady || fixCycles > 0) return null;
  if (readback.state !== "reported") return { do: "start", work: "readback" };
  if (readback.outcome === "match") return { do: "record_plan_check" };
  if (readback.outcome === "mismatch") return decide("the read-back does not match the plan; a corrected contract is a new package");
  return stopped("readback", readback);
}

function fix({ verdict, fixCycles, earlierFixCycles, fixingHead, head, implementation: lane }: PackageFacts, route: Route): Step | null {
  const limit = MAX_FIX_CYCLES[route];
  const used = earlierFixCycles + fixCycles;
  const earlier = earlierFixCycles > 0 ? ` (${earlierFixCycles} of the packages it replaces)` : "";
  const overLimit = () => decide(`the review still fails after ${used} fix cycle(s)${earlier}, and ${limit} is the limit on the ${route} route${route === "medium-risk" ? "; to go on, write a new package with route: high-risk" : ""}`);
  // A cycle is still open until its worker reports, and its commit is not the one it set out to fix.
  const open = fixCycles > 0 && (lane.state !== "reported" || (verdict === "FAIL" && fixingHead === head));
  if (open) {
    if (used > limit) return overLimit();
    if (lane.state !== "reported") return { do: "start", work: "fix", cycle: fixCycles };
    if (lane.outcome === "ready") return decide(`fix cycle ${fixCycles} was reported ready with no new commit`, "implementation");
    return stopped("implementation", lane);
  }
  if (verdict !== "FAIL") return null;
  return used >= limit ? overLimit() : { do: "start", work: "fix", cycle: fixCycles + 1 };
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
