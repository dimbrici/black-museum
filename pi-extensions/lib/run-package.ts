/**
 * The engine of bm_next and `bm next`: read what the record says about a package, carry out the
 * one step that is open, and go on until a worker is busy or someone has to decide.
 *
 *   read-back (high risk) -> implementation -> handoff check -> review -> fix cycles
 *   -> ACCEPTED -> human approval -> merge -> INTEGRATED
 *
 * nextStep decides which step is open; the helpers (check_report.py, review_snapshot.py,
 * record_review.py, merge_package.py) decide whether a check passes; ledgerUpdate writes.
 * This file only connects them. The executor is a worker, or the caller itself: the Orchestrator on
 * the low-risk route, and a client agent (caller.ts) on every route it may take. It works in the
 * same kind of folder and hands in the same report and result file (own_work.py), so every step
 * after that is the same.
 * Every step is recorded before the next one is read, so a
 * call that was cut off is repeated by calling again.
 */

import { resolve } from "node:path";
import type { Caller } from "./caller.ts";
import { putBack, setAside } from "./earlier-report.ts";
import { assign, closeOwn, laneState, ownWork, readDispatches, writeDispatch } from "./lanes.ts";
import type { Assignment, Dispatch, Dispatches, Sighting } from "./lanes.ts";
import { fixLoop, packageLedger, planChecked } from "./ledger-update.ts";
import type { FixLoop } from "./ledger-update.ts";
import { isHalted, nextStep } from "./next-step.ts";
import type { LaneName, PackageFacts, Route, Step } from "./next-step.ts";

export type HelperStep = "status" | "handoff" | "compareReview" | "recordReview" | "merge" | "prepareFolder" | "ownWork";

export type RunOutcome =
  | "started"
  | "own_work"
  | "waiting"
  | "question"
  | "handoff_returned"
  | "handoff_failed"
  | "review_failed"
  | "review_void"
  | "needs_approval"
  | "merge_failed"
  | "integrated"
  | "blocked";

export interface RunRequest {
  cwd: string;
  id: string;
  /** The human's own words that approve this merge. Without them the package waits. */
  mergeApproval?: string;
  /** For the worker that asked something or stopped: the answer or the instruction. */
  message?: string;
  /** For the Orchestrator, who does the work: true for itself, false to hand its open work to a worker. */
  self?: boolean;
  /** Hands in own work: how each claim and spec reference was shown, and an open `doubt`. */
  shown?: Record<string, string>;
}

export interface RunDeps {
  /** Who asks, which sets who writes the code and which commands the answers name. */
  caller: Caller;
  /** Run one helper for this package and return its raw result. */
  run(step: HelperStep, args?: string[]): Promise<{ code: number; stdout: string; stderr: string }>;
  /** Look at a worker. Throws when it cannot tell whether the worker is there. */
  see(worker: Dispatch): Promise<Sighting>;
  /** Start a worker; returns what to tell the caller about it. */
  start(assignment: Assignment): Promise<string>;
  /** Send a live worker a prompt, and watch for its next result. */
  tell(worker: Dispatch, message: string): Promise<void>;
}

export interface RunResult {
  outcome: RunOutcome;
  text: string;
}

/** What `merge_package.py --status` prints. */
interface Status {
  state: string | null;
  authorized: boolean;
  /** An approval is on record, but for an earlier commit. */
  lapsed: boolean;
  scope: string;
  head: string | null;
  /** The check the merge would still refuse on. */
  missing: "handoff" | "route" | "review" | null;
  /** The commit of an earlier merge of this branch head, when one was made. */
  merged: string | null;
  review: "PASS" | "FAIL" | null;
  route: Route | null;
  reason: string;
  report: string;
  /** The package that corrects this one, which closes it. */
  replaced_by?: string | null;
  /** All packages this one corrects, newest first. */
  replaces: string[];
}

interface World {
  status: Status;
  loop: FixLoop;
  workers: Dispatches;
  seen: Partial<Record<LaneName, Sighting>>;
  facts: PackageFacts;
}

/** How often a failed handoff check goes back to the same worker before someone has to look. */
const MAX_RETURNS = 2;
/** merge_package.py's exit codes for a branch that has to change: files conflict, or a check fails on both sides together. */
const MERGE_CONFLICT = 4;
const MERGE_REGRESSION = 5;
/** What is left to do on a branch that did not merge. */
const MERGE_WORK: Extract<Step, { do: "start" }> = { do: "start", work: "implementation" };
const CLOSED_STATES = ["INTEGRATED", "BLOCKED", "ESCALATED"];
const ACCEPTED_STATES = ["ACCEPTED", "AWAITING_INTEGRATION"];

const output = (r: { stdout: string; stderr: string }) => (r.stdout + r.stderr).trim();
const oneLine = (text?: string) => (text ?? "").replace(/\s+/g, " ").trim();

/** Whether the ledger holds an ACCEPTED state section: once it does, the package has been accepted. */
function hasAccepted(text: string): boolean {
  return text.split(/\r?\n/).some((line) => /^## ACCEPTED(?:[ \t]|$)/.test(line));
}

const approvalNotRecorded = (id: string) =>
  `The approval was not recorded for ${id}: the code changed (or is being changed) since the package was accepted. Tell the human what changed, and ask them again about the finished code.`;

export async function runPackage(request: RunRequest, deps: RunDeps): Promise<RunResult> {
  const { cwd, id } = request;
  const { caller } = deps;
  const ledger = packageLedger(cwd, id);

  let world = await look();
  if (world.status.replaced_by) {
    return { outcome: "blocked", text: `${id} was replaced by ${world.status.replaced_by}. NEXT: ${caller.goOn(world.status.replaced_by)}.` };
  }
  const approval = oneLine(request.mergeApproval);
  let outdated = false;
  if (approval && !world.status.authorized && world.status.route && !CLOSED_STATES.includes(world.status.state ?? "")) {
    // Before the first acceptance, words are an approval in advance. Once the ledger holds an
    // acceptance, they count only for code accepted now at this head, with nothing missing or handed in.
    const { state, missing, head, scope } = world.status;
    const accepted = ACCEPTED_STATES.includes(state ?? "");
    const finished = accepted && !request.shown && missing === null && nextStep(world.facts).do === "ask_approval";
    outdated = hasAccepted(ledger.read()) && !finished;
    if (!outdated) {
      ledger.append("Merge authorized", `scope: ${scope}${finished ? `\ncommit: ${head}` : ""}\nhuman: ${approval}`);
      world = await look();
    }
  }
  const result = await proceed();
  return outdated ? { ...result, text: `${result.text}\n${approvalNotRecorded(id)}` } : result;

  async function proceed(): Promise<RunResult> {
    if (request.message?.trim()) return passOn(request.message.trim());
    if (request.self === false && ownWork(world.workers)) {
      closeOwn(cwd, id);
      world = await look();
    }
    if (request.self && !ownWork(world.workers)) return takeOn();
    const unanswered = request.shown && failedReview();
    if (request.shown && !unanswered) {
      const problem = await handIn(request.shown);
      if (problem) return problem;
      world = await look();
    }

    const done = new Set<Step["do"]>();
    for (;;) {
      const step = nextStep(world.facts);
      if (done.has(step.do)) {
        return { outcome: "blocked", text: `the step ${step.do} of ${id} ran, but its result is not recorded at ${world.status.head}.` };
      }
      done.add(step.do);
      const result = await carryOut(step);
      if (result) return unanswered ? { ...result, text: `Not handed in: the review of this code failed, and that comes first.\n${result.text}` } : result;
      world = await look();
    }
  }

  /** The review failed and its fix round is not open yet. A new commit now would hide that failure. */
  function failedReview(): boolean {
    const step = nextStep(world.facts);
    return world.status.review === "FAIL" && ((step.do === "start" && step.work === "fix") || (step.do === "decide" && !step.work));
  }

  async function look(): Promise<World> {
    const res = await deps.run("status");
    if (res.code !== 0) throw new Error(output(res) || `no status for package ${id}`);
    const status: Status = JSON.parse(res.stdout);
    const text = ledger.read();
    const loop = fixLoop(text);
    const earlierFixCycles = status.replaces.reduce((sum, old) => sum + fixLoop(packageLedger(cwd, old).read()).cycles, 0);
    const workers = readDispatches(cwd, id);
    const seen: World["seen"] = {};
    for (const work of Object.keys(workers) as LaneName[]) seen[work] = await deps.see(workers[work]!);
    return { status, loop, workers, seen, facts: gather(status, loop, earlierFixCycles, planChecked(text), workers, seen) };
  }

  /** Do one step. A result ends the call; null means the record moved on, so read it again. */
  async function carryOut(step: Step): Promise<RunResult | null> {
    const { status, loop, workers } = world;
    switch (step.do) {
      case "start":
        if (caller.writesCode && status.route === "high-risk") return notForClient();
        if (mergeLeftOpen(step)) return startMerge(caller.writesCode);
        return caller.writesCode && (step.work === "implementation" || step.work === "fix") ? startOwn(step) : start(step);
      case "wait":
        return waiting(step.work);
      case "answer":
        return {
          outcome: "question",
          text: `${workers[step.work]!.agent} asks: ${step.question}\nNEXT: ${caller.answer(id, workers[step.work]!.agent)}.`,
        };
      case "decide":
        if (isHalted(world.facts)) return { outcome: "blocked", text: `${id} needs a decision: ${step.why}; ${caller.reopen}.` };
        if (step.work === "implementation" && ownWork(workers)) return workOn(ownWork(workers)!, `${step.why}.`);
        if (step.work === "implementation" && world.seen.implementation!.agent === "gone") {
          return { outcome: "blocked", text: `${id} needs a decision: ${step.why}.\n${replaceGone()}` };
        }
        return { outcome: "blocked", text: `${id} needs a decision: ${step.why}.${step.work ? `\n${howToGoOn(step.work)}` : caller.writesCode ? `\nNEXT: ${caller.giveUp}.` : ""}` };
      case "record_plan_check":
        ledger.append("Plan checked", `result: match\nread-back: ${workers.readback!.report}`);
        return null;
      case "check_handoff":
        return checkHandoff();
      case "record_review":
        return recordReview();
      case "accept":
        if (loop.open) ledger.append("Loop stopped", "reason: completed");
        ledger.append(
          "ACCEPTED",
          `route: ${status.route} (${status.reason})\ncommit: ${status.head}\nhandoff check: ready\nreview: ${status.review ?? "not needed"}\nreport: ${status.report}`,
        );
        return null;
      case "ask_approval":
        if (status.state !== "AWAITING_INTEGRATION") ledger.append("AWAITING_INTEGRATION", `scope: ${status.scope}`);
        return {
          outcome: "needs_approval",
          text: `${id} is accepted and waits for the human to approve the merge ${status.scope}${status.lapsed && !outdated ? `. The code changed after they approved it, so that approval does not count any more: tell them what changed` : ""}. NEXT: ask, then ${caller.approve(id)}.`,
        };
      case "merge": {
        const merged = await deps.run("merge");
        if (merged.code === 0) return integrated(/COMMIT=(\S+)/.exec(merged.stdout)?.[1]);
        const why = output(merged);
        if (merged.code !== MERGE_CONFLICT && merged.code !== MERGE_REGRESSION) return mergeFailed(why);
        if (caller.writesCode && status.route === "high-risk") return notForClient(why);
        const own = ownWork(workers);
        return own ? ownTakesBase(own, why) : handBack(why);
      }
      case "record_merge":
        return integrated(status.merged ?? undefined);
      case "nothing":
        return { outcome: "integrated", text: `${id} is already integrated.` };
    }
  }

  function integrated(commit?: string): RunResult {
    const { scope } = world.status;
    ledger.append("INTEGRATED", `scope: ${scope}${commit ? `\ncommit: ${commit}` : ""}`);
    closeOwn(cwd, id);
    return { outcome: "integrated", text: `${id} is merged (${scope}${commit ? `, ${commit}` : ""}) and recorded as INTEGRATED.` };
  }

  async function start(step: Extract<Step, { do: "start" }>, takesBase = false): Promise<RunResult> {
    const { status, loop, workers } = world;
    const work: LaneName = step.work === "fix" ? "implementation" : step.work === "recheck" ? "review" : step.work;
    const extra: Pick<Assignment, "fixCycle" | "findings" | "takesBase"> = takesBase ? { takesBase } : {};
    let cycle = loop.cycles;
    if (step.work === "fix") {
      cycle = step.cycle;
      const findings = openCycle(cycle);
      if (!findings) return noFindings(cycle);
      Object.assign(extra, { fixCycle: cycle, findings });
    }
    if (step.work === "recheck" && loop.findings) extra.findings = loop.findings;

    const n = (workers[work]?.n ?? 0) + 1;
    const assignment = assign(id, status.report, work, n, extra);
    const { agent, task, report } = assignment;
    // Recorded first as well: a worker that started unseen would get a second one beside it.
    writeDispatch(cwd, id, work, { n, agent, task, report, cycle, head: status.head, armedAt: Date.now(), returned: 0, ...(takesBase ? { takesBase } : {}) });
    const note = await deps.start(assignment);
    const state = step.work === "implementation" ? "IMPLEMENTING" : work === "review" ? "REVIEWING" : null;
    if (state && status.state !== state) {
      ledger.append(state, `route: ${status.route} (${status.reason})\nworker: ${agent}${status.head ? `\ncommit: ${status.head}` : ""}`);
    }
    return { outcome: "started", text: `${note}\nNEXT: ${caller.afterStart(id, agent)}.` };
  }

  /** Record that a fix cycle starts, and return its findings; null when no review file is known. */
  function openCycle(cycle: number): string | null {
    const { status, loop, workers } = world;
    const reopened = loop.cycles === cycle;
    const findings = (reopened ? loop.findings : null) ?? workers.review?.report ?? null;
    if (!findings) return null;
    // Written before the work starts, so a start that is cut off stays in this cycle.
    if (!reopened) ledger.append(`Fix cycle ${cycle}`, `commit: ${status.head}\nfindings: ${findings}`);
    setAside(resolve(cwd, status.report), cycle);
    return findings;
  }

  function noFindings(cycle: number): RunResult {
    return { outcome: "blocked", text: `the review of ${id} is FAIL, but no review file is on record. NEXT: append a 'Fix cycle ${cycle}' section with the lines "commit: ${world.status.head}" and "findings: <path>", then ${caller.goOn(id)} again.` };
  }

  /** The Orchestrator asks to do the work itself. */
  async function takeOn(): Promise<RunResult> {
    const { status, workers } = world;
    if (status.route !== "low-risk") {
      return { outcome: "blocked", text: `${id} is on the ${status.route ?? "unknown"} route (${status.reason}), and only low-risk work may be done without a worker. NEXT: ${caller.goOn(id)} without self.` };
    }
    const step = nextStep(world.facts);
    if (step.do !== "start" || step.work !== "implementation") {
      const busy = workers.implementation?.agent;
      throw new Error(`${id} has no work to start${busy ? `: ${busy} has it` : ""}. Call bm_next without self to see what is open.`);
    }
    return mergeLeftOpen(step) ? startMerge(true) : startOwn(step);
  }

  /** The caller does the work, in the folder and on the branch a worker would get. */
  async function startOwn(step: Extract<Step, { do: "start" }>, takesBase = false): Promise<RunResult> {
    const { status, loop, workers } = world;
    const cycle = step.work === "fix" ? step.cycle : loop.cycles;
    if (step.work === "fix" && !openCycle(cycle)) return noFindings(cycle);
    const folder: string = JSON.parse(await must("prepareFolder")).worktree;
    const n = (workers.implementation?.n ?? 0) + 1;
    const { agent, task, report } = assign(id, status.report, "implementation", n);
    const own: Dispatch = { n, agent, task, report, cycle, head: status.head, armedAt: Date.now(), returned: 0, own: folder, ...(takesBase ? { takesBase } : {}) };
    writeDispatch(cwd, id, "implementation", own);
    if (status.state !== "IMPLEMENTING") ledger.append("IMPLEMENTING", `route: ${status.route} (${status.reason})\nworker: ${caller.name} itself\nfolder: ${folder}`);
    return workOn(own);
  }

  function workOn(own: Dispatch, problem?: string): RunResult {
    const findings = own.cycle > 0 ? fixLoop(ledger.read()).findings : null;
    const open = own.head === world.status.head;
    const merge = ` The other side is merged into your ${open ? "folder and not committed yet, with conflict markers where files clash" : "branch"}. Keep what both sides meant.`;
    const fixed = findings ? ` The findings in ${findings} were fixed before; say again in shown under "fixed" what was done about each.` : "";
    const fix = own.takesBase ? merge + fixed : findings ? ` This is fix cycle ${own.cycle}: fix only the findings in ${findings}, each of which has a failing case, and say in shown under "fixed" what you did about each.` : "";
    return {
      outcome: "own_work",
      text: `${problem ? `${problem}\n` : ""}The work is yours, in ${own.own}. Edit and test only there; do not commit.${fix}\nNEXT: ${caller.handIn(id)}. It commits, runs the checks and goes on to the next step.`,
    };
  }

  /** Commit and report own work. Returns why it could not be handed in, or null. */
  async function handIn(shown: Record<string, string>): Promise<RunResult | null> {
    const own = ownWork(world.workers);
    if (!own) throw new Error(`you are not doing ${id} yourself, so there is nothing to hand in. Its worker reports for itself.`);
    const handed = await check("ownWork", [JSON.stringify(shown)]);
    if (handed.code === 0) return null;
    world = await look(); // It may have committed before it said no.
    return workOn(own, output(handed));
  }

  /** What was handed in does not count any more; the next hand-in does. */
  function reopen(own: Dispatch): void {
    writeDispatch(cwd, id, "implementation", { ...own, armedAt: Date.now() });
  }

  /** The merge failed, and the package's folder holds nothing new to work on. */
  function mergeFailed(why: string): RunResult {
    const own = ownWork(world.workers);
    const change = own
      ? `after a change in ${own.own}, ${caller.handIn(id)}`
      : `when the branch has to change, ${!liveExecutor() ? caller.replace(id) : caller.writesCode ? "tell the human" : "call bm_next with message telling the executor what to do"}`;
    return { outcome: "merge_failed", text: `${why}\nNEXT: put that right, then ${caller.goOn(id)} again; ${change}.` };
  }

  /** Bring the base into the package's folder. Returns why it is not there, or null. */
  async function takeBase(): Promise<string | null> {
    const { merging, refused } = JSON.parse(await must("ownWork", ["--take-base"]));
    if (merging) return null;
    return refused ? `Git could not bring the base into the folder of ${id}: ${refused}` : "The branch holds all of the base already, so the cause may be outside it.";
  }

  /** The caller's own branch has to change before it can merge. */
  async function ownTakesBase(own: Dispatch, why: string): Promise<RunResult> {
    const missing = await takeBase();
    if (missing) return mergeFailed(`${why}\n${missing}`);
    const reopened = { ...own, armedAt: Date.now(), head: world.status.head, takesBase: true };
    writeDispatch(cwd, id, "implementation", reopened);
    return { outcome: "merge_failed", text: workOn(reopened, why).text };
  }

  function notForClient(why?: string): RunResult {
    return { outcome: "blocked", text: `${why ? `${why}\n` : ""}${id} is on the high-risk route (${world.status.reason}). ${caller.noHighRisk}` };
  }

  /**
   * The finished branch has to change before it can merge. An executor may not run `git merge`, so
   * code brings the base into its folder; it sorts that out, or a new one does when it is gone.
   */
  async function handBack(why: string): Promise<RunResult> {
    const here = liveExecutor();
    if (!here) return startMerge(caller.writesCode, why);
    if (caller.writesCode) return { outcome: "merge_failed", text: `${why}\n${howToGoOn("implementation")}` };
    if (here.returned >= MAX_RETURNS) {
      return { outcome: "merge_failed", text: `${why}\nIt went back to ${here.agent} ${here.returned} times already. ${howToGoOn("implementation")}` };
    }
    await must("prepareFolder");
    const missing = await takeBase();
    if (missing) return mergeFailed(`${why}\n${missing}`);
    await tell(
      "implementation",
      { ...here, returned: here.returned + 1, takesBase: true, head: world.status.head },
      `The merge of package ${id} failed:\n\n${why}\n\nThe base is now merged into your worktree and not committed yet, with conflict markers where files clash. Keep what both sides meant, run the package's checks, finish with git add and git commit, add what you changed to the end of your report and stop.`,
    );
    return { outcome: "merge_failed", text: `${why}\nSent back to ${here.agent}, with the base merged into its folder. NEXT: call orch_wait.` };
  }

  /** Nobody is there to sort out the merge: the caller does it itself, or a new executor. */
  async function startMerge(self: boolean, why?: string): Promise<RunResult> {
    const said = why ? `${why}\n` : "";
    await must("prepareFolder");
    const missing = await takeBase();
    if (missing) return mergeFailed(`${said}${missing}`);
    const started = await (self ? startOwn(MERGE_WORK, true) : start(MERGE_WORK, true));
    return { ...started, text: `${said}${started.text}` };
  }

  /** An executor that may still be there. */
  function liveExecutor(): Dispatch | null {
    const worker = world.workers.implementation;
    return worker && !worker.void && world.seen.implementation!.agent !== "gone" ? worker : null;
  }

  /** The last executor left before it committed the merge it was given, so the next one gets that same work. */
  function mergeLeftOpen(step: Extract<Step, { do: "start" }>): boolean {
    const last = world.workers.implementation;
    return (step.work === "implementation" || step.work === "fix") && last?.takesBase === true && last.head === world.status.head;
  }

  function waiting(work: LaneName): RunResult {
    const own = work === "implementation" && ownWork(world.workers);
    if (own) return workOn(own);
    const { agent, report } = world.workers[work]!;
    const state = world.seen[work]!.agent;
    if (caller.writesCode && work === "review") return { outcome: "waiting", text: `${agent} has given no verdict yet. NEXT: ${caller.sameReviewer(id, report)}.` };
    if (caller.writesCode) return { outcome: "waiting", text: `${agent} has not reported. ${howToGoOn(work)}` };
    if (state === "working") return { outcome: "waiting", text: `${agent} is still working. NEXT: call orch_wait.` };
    return {
      outcome: "waiting",
      text: `${agent} is ${state} and has not reported. If it only just started, call orch_wait. Otherwise read its last turn with orch_status. ${howToGoOn(work)}`,
    };
  }

  function howToGoOn(work: LaneName): string {
    const { agent, report } = world.workers[work]!;
    if (caller.writesCode && work === "review") return `NEXT: ${caller.sameReviewer(id, report)}.`;
    if (world.seen[work]!.agent === "gone") return `${agent} is gone.`;
    return `NEXT: ${caller.steer(agent)}.`;
  }

  /** The worker the open step is about; the executor, when its finished work has to change. */
  function reader(step: Step): LaneName | null {
    if (step.do === "wait" || step.do === "answer" || step.do === "decide") return step.work ?? null;
    return step.do === "check_handoff" || step.do === "ask_approval" || step.do === "merge" ? "implementation" : null;
  }

  async function passOn(message: string): Promise<RunResult> {
    const work = reader(nextStep(world.facts));
    if (work === "implementation" && ownWork(world.workers)) throw new Error(`you are doing ${id} yourself, so there is no worker to tell.`);
    const worker = work && world.workers[work];
    if (!work || !worker || worker.void || world.seen[work]!.agent === "gone") {
      throw new Error(`no worker of ${id} is there to read the message. Call bm_next without it to see what is open.`);
    }
    await tell(work, worker, message);
    return { outcome: "waiting", text: `told ${worker.agent}. NEXT: call orch_wait.` };
  }

  async function tell(work: LaneName, worker: Dispatch, message: string): Promise<void> {
    // The result it gave before is answered now, so only a later one counts.
    writeDispatch(cwd, id, work, { ...worker, armedAt: Date.now() });
    try {
      await deps.tell(worker, message);
    } catch (cause) {
      writeDispatch(cwd, id, work, worker);
      throw cause;
    }
  }

  /** The executor left and its result is of no use, so the next call starts the work again. */
  function replaceGone(): string {
    const worker = world.workers.implementation!;
    writeDispatch(cwd, id, "implementation", { ...worker, void: true });
    return `${worker.agent} is gone. NEXT: ${caller.takeOver(id)}.`;
  }

  async function checkHandoff(): Promise<RunResult | null> {
    const own = ownWork(world.workers);
    const { cycles } = world.loop;
    if (cycles > 0) putBack(resolve(cwd, world.status.report), cycles);
    const res = await check("handoff", cycles > 0 ? ["--re-review"] : []);
    if (res.code === 0) return null;
    const failed = output(res).split("\n").filter((l) => !l.startsWith("ok ")).join("\n");
    if (own) {
      reopen(own);
      return { outcome: "handoff_failed", text: workOn(own, failed).text };
    }
    const worker = world.workers.implementation!;
    if (world.seen.implementation!.agent === "gone") return { outcome: "handoff_failed", text: `${failed}\n${replaceGone()}` };
    if (worker.returned >= MAX_RETURNS) {
      return { outcome: "handoff_failed", text: `${failed}\nIt went back to ${worker.agent} ${worker.returned} times already. ${howToGoOn("implementation")}` };
    }
    if (caller.writesCode) return { outcome: "handoff_failed", text: `${failed}\n${howToGoOn("implementation")}` };
    await tell(
      "implementation",
      { ...worker, returned: worker.returned + 1 },
      `The handoff check of package ${id} failed:\n\n${failed}\n\nFix this within the package's scope, commit, update your report and stop.`,
    );
    return { outcome: "handoff_returned", text: `${failed}\nSent back to ${worker.agent}. NEXT: call orch_wait.` };
  }

  /** A verdict counts only for the tree the reviewer saw, so that is proved first. */
  async function recordReview(): Promise<RunResult | null> {
    const worker = world.workers.review!;
    const unusable = (why: string): RunResult => {
      writeDispatch(cwd, id, "review", { ...worker, void: true });
      return { outcome: "review_void", text: `${why}\nNEXT: ${caller.goOn(id)} again to start a fresh review.` };
    };
    const compared = await check("compareReview", [worker.task]);
    if (compared.code !== 0) return unusable(`the review does not count, because the tree changed since it started:\n${output(compared)}`);
    const recorded = await check("recordReview", [worker.report]);
    if (recorded.code !== 0) return unusable(`the review gave no verdict: ${output(recorded)}`);
    if (output(recorded).includes("record_review: PASS")) return null;
    return {
      outcome: "review_failed",
      text: `the review is FAIL. Findings: ${worker.report}\nNEXT: read them. Each blocking finding has a failing case that code ran. If the cases test what was asked and the fix stays in scope, ${caller.goOn(id)} again: it goes on with the next fix cycle, or says that the route allows none. Otherwise ${caller.giveUp}.`,
    };
  }

  /** The output of a step that has no "no": anything but success is an error. */
  async function must(step: HelperStep, args: string[] = []): Promise<string> {
    const res = await check(step, args);
    if (res.code !== 0) throw new Error(output(res));
    return res.stdout;
  }

  /** The checks exit 1 for "no" and 2 when they could not run at all, which says nothing about the package. */
  async function check(step: HelperStep, args: string[]) {
    const res = await deps.run(step, args);
    if (res.code !== 0 && res.code !== 1) throw new Error(output(res) || `${step} exited ${res.code}`);
    return res;
  }
}

function gather(status: Status, loop: FixLoop, earlierFixCycles: number, checked: boolean, workers: Dispatches, seen: World["seen"]): PackageFacts {
  const now = { head: status.head, cycle: loop.cycles };
  const lane = (work: LaneName) => laneState(work, workers[work], seen[work], now);
  const handoffReady = status.missing !== "handoff";
  let implementation = lane("implementation");
  // The handoff check passes only on a ready report, so its record stands in for a lost one.
  const fixDue = loop.cycles > 0 && loop.commit === status.head;
  if (implementation.state === "absent" && handoffReady && !fixDue) implementation = { state: "reported", outcome: "ready" };
  return {
    route: status.route,
    routeReason: status.reason,
    ledgerState: status.state,
    planChecked: checked,
    head: status.head,
    handoffReady,
    verdict: status.review,
    fixCycles: loop.cycles,
    earlierFixCycles,
    fixingHead: loop.commit,
    merged: status.merged !== null,
    mergeAuthorized: status.authorized,
    loopOpen: loop.open,
    readback: lane("readback"),
    implementation,
    review: lane("review"),
  };
}
