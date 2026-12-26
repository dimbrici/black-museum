/**
 * The life of a package as a model, and a search through every order of steps in it.
 *
 * Real: nextStep, which picks the open step. The rest is written by hand from the code named
 * beside it: what orch_run and the Python helpers do with a step, what workers do, and what the
 * human does. When one of those moves to TypeScript as a pure function, call it here instead.
 *
 * A `Design` switches single decisions off, so package-life.test.mjs can show that the rules
 * notice when one is missing.
 */

import { nextStep } from "../lib/next-step.ts";
import type { Lane, PackageFacts, Step } from "../lib/next-step.ts";

const ROUTES = ["low-risk", "medium-risk", "high-risk"] as const;
const MAX_FIXES = [0, 1, 3];
/** Replacements have no limit; two are enough to go up, and wrongly down again. */
const MAX_PACKAGES = 3;

type Approval = "none" | "in advance" | "for this code" | "lapsed";

interface State {
  package: number;
  /** An index into ROUTES. `risk` is what the answers gave; the route is that or higher. */
  risk: number;
  route: number;
  hasWork: boolean;
  planChecked: boolean;
  /** "absent", "running", "lost", or the outcome it reported. */
  readback: string;
  executor: string;
  reviewer: string;
  executorHere: boolean;
  hasFindingsSection: boolean;
  /** The next two are about the code as it is now. */
  checked: boolean;
  verdict: "PASS" | "FAIL" | null;
  /** A test that failed a review is on record and runs again. */
  failedTestKept: boolean;
  fixes: number;
  fixingThis: boolean;
  loopOpen: boolean;
  ledger: string;
  approval: Approval;
  conflict: boolean;
  merged: boolean;
  /** Only the rules read the rest; bm has no such record. */
  highestRoute: number;
  failedTestStillFails: boolean;
  approvedInAdvance: boolean;
  approvedThisCode: boolean;
}

export interface Design {
  /** open_package.py keep_route */
  replacementKeepsRoute: boolean;
  /** review_cases.py earlier_failures */
  replacementKeepsFailedTests: boolean;
  /** fragments/implementation-fix.md asks for "Addressed findings", which check_report.py wants */
  fixReportHasSection: boolean;
  /** run-package.ts handBack */
  conflictGetsExecutor: boolean;
  /** merge_package.py covered */
  approvalIsForTheCode: boolean;
  /** run-package.ts `outdated`: words about accepted code that has changed since are no approval in advance */
  lateWordsDoNotCount: boolean;
}

export const AS_BUILT: Design = {
  replacementKeepsRoute: true,
  replacementKeepsFailedTests: true,
  fixReportHasSection: true,
  conflictGetsExecutor: true,
  approvalIsForTheCode: true,
  lateWordsDoNotCount: true,
};

/** `givesUp`: possible, but no way to finish the work. */
interface Move {
  does: string;
  to: State;
  givesUp?: boolean;
}

const opened = (risk: number): State => ({
  package: 1, risk, route: risk, hasWork: false, planChecked: false, readback: "absent", executor: "absent", reviewer: "absent",
  executorHere: false, hasFindingsSection: false, checked: false, verdict: null, failedTestKept: false, fixes: 0, fixingThis: false,
  loopOpen: false, ledger: "READY", approval: "none", conflict: false, merged: false,
  highestRoute: risk, failedTestStillFails: false, approvedInAdvance: false, approvedThisCode: false,
});

function lane(is: string): Lane {
  return is === "absent" || is === "running" || is === "lost" ? { state: is } : { state: "reported", outcome: is };
}

/** What run-package.ts gather() makes of the record. */
function facts(s: State): PackageFacts {
  const checkStandsIn = s.executor === "absent" && s.checked && !(s.fixes > 0 && s.fixingThis);
  return {
    route: ROUTES[s.route], routeReason: "", ledgerState: s.ledger, planChecked: s.planChecked, head: s.hasWork ? "now" : null,
    handoffReady: s.checked, verdict: s.verdict, fixCycles: s.fixes, fixingHead: s.fixingThis ? "now" : "earlier",
    merged: s.merged, mergeAuthorized: s.approval === "in advance" || s.approval === "for this code", loopOpen: s.loopOpen,
    readback: lane(s.readback), implementation: lane(checkStandsIn ? "ready" : s.executor), review: lane(s.reviewer),
  };
}

/** What orch_run does with the open step (run-package.ts carryOut, and the helper it calls). */
function orchRun(s: State, step: Step, design: Design): Move[] {
  const go = (does: string, change: Partial<State>): Move => ({ does, to: { ...s, ...change } });
  const executorStarts = { executor: "running", executorHere: true, ledger: "IMPLEMENTING" };
  switch (step.do) {
    case "start":
      if (step.work === "readback") return [go("the plan check starts", { readback: "running" })];
      if (step.work === "implementation") return [go("an executor starts", { ...executorStarts, hasFindingsSection: false })];
      if (step.work !== "fix") return [go("a reviewer starts", { reviewer: "running", ledger: "REVIEWING" })];
      return [go(`fix cycle ${step.cycle} starts`, {
        ...executorStarts, hasFindingsSection: false, fixes: step.cycle, loopOpen: true, fixingThis: step.cycle > s.fixes || s.fixingThis,
      })];
    case "record_plan_check":
      return [go("the plan check is recorded", { planChecked: true })];
    case "check_handoff":
      if (s.fixes > 0 && !s.hasFindingsSection) return [go("the hand-in is refused: no 'Addressed findings' section", { executor: "running" })];
      return ROUTES.map((name, route) => ({ name, route })).slice(s.route).map(({ name, route }) =>
        go(route > s.route ? `the hand-in passes and a check raises the route to ${name}` : "the hand-in passes",
          { checked: true, route, highestRoute: Math.max(s.highestRoute, route) }));
    case "record_review":
      if (s.reviewer === "fail") return [go("the review is recorded as FAIL", { verdict: "FAIL", failedTestKept: true, failedTestStillFails: true })];
      if (s.failedTestKept && s.failedTestStillFails) return [go("the pass is refused: a test that failed before still fails", { reviewer: "absent" })];
      return [go("the review is recorded as PASS", { verdict: "PASS" })];
    case "accept":
      return [go("the package is accepted", { ledger: "ACCEPTED", loopOpen: false })];
    case "merge":
      if (!s.conflict) return [go("it is merged", { merged: true }), go("the merge hits a conflict", { conflict: true })];
      return design.conflictGetsExecutor ? [go("an executor gets the conflict", { executor: "running", executorHere: true })] : [];
    default:
      return [];
  }
}

function workers(s: State, design: Design): Move[] {
  const go = (does: string, change: Partial<State>, givesUp = false): Move => ({ does, to: { ...s, ...change }, givesUp });
  const out: Move[] = [];
  if (s.readback === "running") out.push(go("the plan check matches", { readback: "match" }), go("the plan check does not match", { readback: "mismatch" }));
  if (s.reviewer === "running") out.push(go("the reviewer says pass", { reviewer: "pass" }), go("the reviewer says fail", { reviewer: "fail" }));
  if (s.executor === "running") {
    const ready = { executor: "ready", hasFindingsSection: s.fixes > 0 && design.fixReportHasSection };
    const approval = s.approval === "for this code" && design.approvalIsForTheCode ? "lapsed" : s.approval;
    const code: Partial<State> = {
      ...ready, hasWork: true, checked: false, verdict: null, reviewer: "absent", fixingThis: false, conflict: false, approval, approvedThisCode: false,
    };
    out.push(go("the executor hands in new code", { ...code, failedTestStillFails: false }));
    if (s.failedTestStillFails) out.push(go("the executor hands in new code that still fails the test", code));
    if (s.hasWork) out.push(go("the executor hands in without a new commit", ready, true));
    out.push(go("the executor rejects the brief", { executor: "brief_rejected" }, true));
    out.push(go("the executor vanishes", { executor: "lost", executorHere: false }, true));
  } else if (s.executorHere) out.push(go("the executor's session is closed", { executorHere: false }));
  return out;
}

function people(s: State, step: Step, design: Design): Move[] {
  const out: Move[] = [];
  const go = (does: string, change: Partial<State>, givesUp = false) => out.push({ does, to: { ...s, ...change }, givesUp });
  const finished = s.ledger === "ACCEPTED" && s.checked;
  if (finished && !s.approvedThisCode) go("the human approves this code", { approval: "for this code", approvedThisCode: true });
  if (s.approval === "none" && s.ledger !== "ACCEPTED") go("the human approves in advance", { approval: "in advance", approvedInAdvance: true });
  if (s.approval === "none" && s.ledger === "ACCEPTED" && !s.checked && !design.lateWordsDoNotCount) {
    go("the human's approval of the accepted code arrives after it changed", { approval: "in advance" });
  }

  // run-package.ts reader(): the steps at which a message reaches the executor
  const reads = ["check_handoff", "ask_approval", "merge"].includes(step.do) || (step.do === "decide" && step.work === "implementation");
  if (reads && s.executorHere) go("a message sends the executor back to work", { executor: "running" });

  if (s.package < MAX_PACKAGES && ![s.readback, s.executor, s.reviewer].includes("running")) {
    for (let asked = s.risk; asked < ROUTES.length; asked++) {
      const route = design.replacementKeepsRoute ? Math.max(asked, s.route) : asked;
      go(`a new package on ${ROUTES[route]} replaces it`, {
        ...opened(s.risk), package: s.package + 1, route, hasWork: s.hasWork, conflict: s.conflict,
        failedTestKept: s.failedTestKept && design.replacementKeepsFailedTests,
        highestRoute: Math.max(s.highestRoute, route), failedTestStillFails: s.failedTestStillFails,
      }, true);
    }
  }
  return out;
}

function moves(s: State, design: Design): Move[] {
  if (s.merged) return [];
  const step = nextStep(facts(s));
  return [...orchRun(s, step, design), ...workers(s, design), ...people(s, step, design)];
}

/** The rules about single states. The numbers are those of the harness spec; the one without is not in it. */
const RULES: Record<string, (s: State) => boolean> = {
  "R1 merged code is approved": (s) => !s.merged || s.approvedInAdvance || s.approvedThisCode,
  "R2 merged code passed the hand-in check": (s) => !s.merged || s.checked,
  "R3 above low risk, merged code passed a review": (s) => !s.merged || s.highestRoute === 0 || s.verdict === "PASS",
  "a test that failed a review passes before the merge": (s) => !s.merged || !s.failedTestStillFails,
  "R8 the route never goes down": (s) => s.route >= s.highestRoute,
  "R9 fix cycles stay within the route's limit": (s) => s.fixes <= MAX_FIXES[s.route],
};
/** The rule about whole lives: while everyone does their job, each one ends in a merge or a question to someone. */
export const CAN_END = "R10 a package can always end";
const ended = (s: State) => s.merged || nextStep(facts(s)).do === "decide";

/** Every state the design can get into, and for each broken rule the shortest way to break it. */
export function explore(design: Design): { states: number; broken: Record<string, string[]> } {
  const seen = new Map<string, { state: State; from: string | null; does: string }>();
  const before = new Map<string, string[]>();
  const add = (state: State, from: string | null, does: string) => {
    const key = JSON.stringify(state);
    if (!seen.has(key)) seen.set(key, { state, from, does });
    return key;
  };
  for (const risk of ROUTES.keys()) add(opened(risk), null, `a package opens on ${ROUTES[risk]}`);
  // A Map also visits what is added on the way, in order, so the first way found is a shortest one.
  for (const [key, { state }] of seen) {
    for (const { does, to, givesUp } of moves(state, design)) {
      const next = add(to, key, does);
      if (!givesUp) before.set(next, [...(before.get(next) ?? []), key]);
    }
  }

  const canEnd = new Set([...seen].filter(([, { state }]) => ended(state)).map(([key]) => key));
  for (const key of canEnd) for (const earlier of before.get(key) ?? []) canEnd.add(earlier);

  const way = (key: string | null): string[] => (key === null ? [] : [...way(seen.get(key)!.from), seen.get(key)!.does]);
  const broken: Record<string, string[]> = {};
  const look = (rule: string, holds: (key: string, s: State) => boolean) => {
    for (const [key, { state }] of seen) if (!holds(key, state)) return void (broken[rule] = way(key));
  };
  for (const [rule, holds] of Object.entries(RULES)) look(rule, (_, s) => holds(s));
  look(CAN_END, (key) => canEnd.has(key));
  return { states: seen.size, broken };
}
