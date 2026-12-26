/**
 * Why a worker stands still, as a model: one worker, one long command of its own, and the two
 * watchers. herdr only says "idle", so the reason has to come from what bm knows.
 *
 * Real: judgeStop, which judges a worker's stop, and decide, which the command's watcher follows.
 * By hand: awaitsCommand (run-store.mjs), the settle hook around judgeStop (orch-report.ts), the
 * worker's watcher (relay-script.mjs with session-turn.mjs), and everything people and models do.
 */

import { judgeStop } from "../lib/orch-report.mjs";
import { decide } from "../lib/run-relay.mjs";
import { KNOCK_GRACE_SECONDS, OVERLONG_DEFAULT, STALL_DEFAULT } from "../lib/run-store.mjs";
import type { Model, Move } from "./search.ts";

interface State {
  worker: "working" | "idle" | "gone";
  /** How its last turn ended. */
  ended: "stop" | "error" | "aborted" | null;
  finished: boolean;
  reminded: boolean;
  result: string | null;
  /** Its long command. "quiet": no output for longer than the stall limit. "overlong": output, but past its time limit. "crashed": gone without an exit code. */
  command: "none" | "running" | "quiet" | "overlong" | "exited" | "crashed" | "stopped";
  /** The command's watcher is alive. */
  commandWatched: boolean;
  /** The last knock about the command: what it said, and what became of it. */
  knock: { key: string; is: "new" | "overdue" | "answered" | "answered long ago" } | null;
  /** The Orchestrator heard why this worker stands still, or the question it still has open. */
  orchestratorKnows: boolean;
}

export interface Design {
  /** orch-report.ts agent_before_settle: a stop while the worker's own command runs is no hand-in */
  waitsForCommand: boolean;
  /** orch-report.ts orch_report: no verdict while the reviewer's own command runs */
  verdictWaitsForCommand: boolean;
  /** run-store.mjs knockIsDue: only a watcher that is alive can wake the worker */
  waitingNeedsWatcher: boolean;
  /** relay-script.mjs, turn_ended and idle_no_delivery */
  everyOtherStopIsReported: boolean;
}

export const AS_BUILT: Design = {
  waitsForCommand: true, verdictWaitsForCommand: true, waitingNeedsWatcher: true, everyOtherStopIsReported: true,
};

const START: State = {
  worker: "working", ended: null, finished: false, reminded: false, result: null, command: "none", commandWatched: false,
  knock: null, orchestratorKnows: false,
};

const runs = (s: State) => ["running", "quiet", "overlong"].includes(s.command);
const handedIn = (s: State) => s.result === "ready" || s.result === "pass";
const over = (s: State) => s.command === "exited" || s.command === "crashed";
const knockedAtEnd = (s: State) => s.knock?.key === "DONE" || s.knock?.key === "CRASHED";
const answered = (s: State) => s.knock?.is.startsWith("answered") ?? false;

/** run-store.mjs awaitsCommand: will the command still wake the worker? */
function awaitsCommand(s: State, design: Design): boolean {
  if (!design.waitsForCommand || (design.waitingNeedsWatcher && !s.commandWatched)) return false;
  return runs(s) || (over(s) && !knockedAtEnd(s));
}

/** A look at the command starts its quiet time again, but not its time limit. */
const afterLook = (s: State): Partial<State> =>
  s.command === "quiet" ? { command: "running", knock: null } : { knock: s.knock && { ...s.knock, is: "answered" } };

/** What the command's watcher does now, by its own rules. */
function watcher(s: State) {
  const now = 1_000_000;
  const ago = { new: 1, overdue: KNOCK_GRACE_SECONDS + 1, answered: KNOCK_GRACE_SECONDS + 1, "answered long ago": OVERLONG_DEFAULT + 1 };
  const at = now - (s.knock ? ago[s.knock.is] : 0);
  const quietSince = now - (s.command === "quiet" ? STALL_DEFAULT + 1 : 0);
  const startedAt = s.command === "overlong" ? now - 3 * OVERLONG_DEFAULT : quietSince;
  const snapshot = {
    state: s.command === "exited" ? "DONE" : s.command === "crashed" ? "CRASHED" : s.command === "stopped" ? "STOPPED" : "RUNNING", escalated: 0,
    started_at: startedAt, log_mtime: quietSince, ack: answered(s) ? at : 0, stall: STALL_DEFAULT, overlong: OVERLONG_DEFAULT,
    extensions_used: 0, deadline: startedAt + OVERLONG_DEFAULT, extension_requested: false, exit_code: 0,
  };
  const window = knockedAtEnd(s) ? 0 : s.knock?.key === "OVERLONG" ? snapshot.deadline : quietSince;
  return decide(snapshot, now, { grace_seconds: KNOCK_GRACE_SECONDS }, s.knock ? [{ key: s.knock.key, at, window }] : []);
}

/** orch-report.ts agent_before_settle */
function stop(s: State, finished: boolean, design: Design): State {
  const idle: State = { ...s, worker: "idle", ended: "stop", finished };
  if (s.result || (design.waitsForCommand && runs(s)) || awaitsCommand(s, design)) return idle;
  const facts = { report: "report.md", reportExists: finished, head: "abc", dirty: [], changed: finished, finalText: "" };
  const verdict = judgeStop("implementation", facts, s.reminded);
  if ("remind" in verdict) return { ...s, finished, reminded: true };
  return { ...idle, result: (verdict.result as { outcome: string }).outcome };
}

function workerMoves(s: State, design: Design): Move<State>[] {
  const go = (does: string, change: Partial<State>): Move<State> => {
    const to = { ...s, ...change };
    // A new result, or a worker that left, is news again.
    const news = to.worker === "gone" || to.result !== s.result;
    return { does, to: news ? { ...to, orchestratorKnows: false } : to, maybe: true };
  };
  if (s.worker !== "working") return [];
  const out = [
    go("the worker stops with its work finished", stop(s, true, design)),
    go("the worker stops with something missing", stop(s, false, design)),
    go("the worker asks a question", { worker: "idle", ended: "stop", result: "question" }),
    go("the worker says it is blocked", { worker: "idle", ended: "stop", result: "blocked" }),
    ...(runs(s) && design.verdictWaitsForCommand ? [] : [go("the reviewer gives its verdict", { worker: "idle", ended: "stop", result: "pass" })]),
    go("the model's provider fails", { worker: "idle", ended: "error" }),
    go("someone interrupts the worker", { worker: "idle", ended: "aborted" }),
    go("the worker's session closes", { worker: "gone" }),
  ];
  if (runs(s)) {
    out.push(go("the worker looks at its command and lets it run", afterLook(s)));
    out.push(go("the worker stops its command", { command: "stopped" }));
  } else {
    if (over(s) && s.knock) out.push(go("the worker looks at its command", { knock: { ...s.knock, is: "answered" } }));
    if (!handedIn(s)) out.push(go("the worker starts a long command", { command: "running", commandWatched: true, knock: null }));
  }
  return out;
}

/** The command itself. Nobody can count on it ending; it may hang for ever. */
function commandMoves(s: State): Move<State>[] {
  if (!runs(s)) return [];
  const out: Move<State>[] = [
    { does: "the command ends", to: { ...s, command: "exited" }, maybe: true },
    { does: "the command is killed", to: { ...s, command: "crashed" }, maybe: true },
  ];
  if (s.command === "running") {
    out.push({ does: "the command says nothing for 5 minutes", to: { ...s, command: "quiet" } });
    out.push({ does: "the command keeps talking past its time limit", to: { ...s, command: "overlong" } });
  }
  return out;
}

/** The two watchers, and the time they wait for. */
function bmMoves(s: State, design: Design): Move<State>[] {
  const out: Move<State>[] = [];
  const go = (does: string, to: Partial<State>) => out.push({ does, to: { ...s, ...to } });
  if (s.commandWatched) out.push({ does: "the command's watcher dies", to: { ...s, commandWatched: false }, maybe: true });
  if (s.commandWatched && s.worker === "gone") go("the command's watcher leaves, because the worker is gone", { commandWatched: false });
  if (s.commandWatched && s.worker !== "gone") {
    for (const act of watcher(s)) {
      if (act.action === "knock") {
        const wakes = s.worker === "idle" ? { worker: "working" as const, orchestratorKnows: s.orchestratorKnows && s.result !== null } : {};
        go("the command's watcher knocks", { ...wakes, knock: { key: act.state!, is: "new" } });
      }
      // It counts as a look, so that it is sent once for a knock.
      if (act.action === "escalate") go("the command's watcher tells the Orchestrator that nobody answered", { ...afterLook(s), orchestratorKnows: s.orchestratorKnows || s.worker === "idle" });
      if (act.action === "exit") go("the command's watcher leaves", { commandWatched: false });
    }
  }
  if (s.knock?.is === "new") go("the knock goes unanswered for 10 minutes", { knock: { ...s.knock, is: "overdue" } });
  if (s.command === "overlong" && s.knock?.is === "answered") go("as much time as the limit passes again", { knock: { ...s.knock, is: "answered long ago" } });

  const quiet = s.worker === "idle" && s.ended === "stop" && !s.result && awaitsCommand(s, design);
  if (s.worker !== "working" && !s.orchestratorKnows && !quiet) {
    const reported = s.worker === "gone" || (s.result && s.result !== "no_report");
    if (reported || design.everyOtherStopIsReported) go("the worker's watcher tells the Orchestrator", { orchestratorKnows: true });
  }
  return out;
}

function orchestratorMoves(s: State): Move<State>[] {
  if (s.worker !== "idle" || !s.orchestratorKnows || handedIn(s)) return [];
  const to: State = { ...s, worker: "working", finished: false, reminded: false, result: null, orchestratorKnows: false };
  return [{ does: "the Orchestrator writes to the worker", to, maybe: true }];
}

export const NO_HAND_IN_WHILE_RUNNING = "R16 work is not handed in while the worker's own command runs";
export const SOMEONE_ACTS = "R17 when a worker stands still, someone else will act";

export const workerIdle = (design: Design): Model<State> => ({
  starts: [{ does: "a worker gets a package", to: START }],
  moves: (s) => [...workerMoves(s, design), ...commandMoves(s), ...bmMoves(s, design), ...orchestratorMoves(s)],
  rules: { [NO_HAND_IN_WHILE_RUNNING]: (s) => !handedIn(s) || !runs(s) },
  always: { rule: SOMEONE_ACTS, reaches: (s) => s.worker === "working" || s.orchestratorKnows },
});
