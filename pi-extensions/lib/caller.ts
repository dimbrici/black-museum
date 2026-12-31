/**
 * Who asks the engines to open a package and to take it further.
 *
 * The steps and the checks are the same for both. What differs is who writes the code, how a
 * worker is reached, and so which command an answer has to name.
 */

import type { Route } from "./next-step.ts";

export interface Caller {
  /** How the ledger names it when it does the work. */
  name: string;
  /** It always writes the code itself and starts its own reviewer, so it has no workers to steer. */
  writesCode: boolean;
  /** The last line after a package was opened. */
  opened(id: string, route: Route): string;
  /** The rest are what to do next, written to follow "NEXT:" or "then". */
  goOn(id: string): string;
  handIn(id: string): string;
  approve(id: string): string;
  afterStart(id: string, agent: string): string;
  /** A reviewer that has not judged yet; `report` is where its review goes. */
  sameReviewer(id: string, report: string): string;
  /** A worker that asked something. */
  answer(id: string, agent: string): string;
  /** A worker that stopped, or has not reported. A client agent can reach no worker of the Orchestrator. */
  steer(agent: string): string;
  /** A worker that is in the way of a package that replaces its own. */
  stopFirst(id: string, agent: string): string;
  /** A worker that left before its work passed the checks. */
  takeOver(id: string): string;
  /** A finished branch that has to change, with nobody there to change it. The new package takes the work along. */
  replace(id: string): string;
  giveUp: string;
  /** For a package that the ledger calls BLOCKED or ESCALATED, which only the Orchestrator writes. */
  reopen: string;
  noHighRisk: string;
}

/** The Orchestrator in its Pi session, with its own tools. */
export const ORCHESTRATOR: Caller = {
  name: "the Orchestrator",
  writesCode: false,
  opened: (id, route) => `NEXT: call bm_next for ${id} to start a worker${route === "low-risk" ? ", or with self: true to do the work yourself" : ""}.`,
  goOn: (id) => `call bm_next for ${id}`,
  handIn: (id) => `call bm_next for ${id} with shown saying how each claim was shown`,
  approve: () => "call bm_next with mergeApproval set to their words",
  afterStart: (id, agent) => `go on with other work or call orch_wait. When ${agent} reports, read its report, then call bm_next for ${id} again`,
  sameReviewer: () => "call orch_wait",
  answer: (id) => `call bm_next for ${id} with message set to the answer`,
  steer: (agent) => `call bm_next with message to tell ${agent} how to go on, or stop it with orch_stop and call bm_next for a new worker. When neither helps, record BLOCKED or ESCALATED with ledger_add`,
  stopFirst: (id) => `Stop it with orch_stop first, then open the package that replaces ${id}`,
  takeOver: () => "call bm_next again to start a new executor on the same branch",
  replace: (id) => `call bm_open with replaces set to ${id}`,
  giveUp: "record ESCALATED with ledger_add",
  reopen: "settle that, then append the state it is in now with ledger_add",
  noHighRisk: "",
};

/** The brief of a reviewer sits beside its review file (built-brief.mjs). */
const briefOf = (report: string) => report.replace(/\.md$/, ".brief.md");
const HIGH_RISK = "This package needs the orchestrator: high risk asks for a plan read-back and a reviewer of another model family. Tell the human.";

const THEIRS = (agent: string) => `tell the human. The orchestrator started ${agent}, so only the orchestrator can answer it, tell it how to go on or stop it`;

/** Any other agent, such as Claude Code, with the `bm` command. */
export const CLIENT: Caller = {
  name: "the client agent",
  writesCode: true,
  opened: (id, route) => (route === "high-risk" ? HIGH_RISK : `NEXT: run \`bm next ${id}\`.`),
  goOn: (id) => `run \`bm next ${id}\``,
  handIn: (id) => `run \`bm next ${id} --done shown.json\`, a file that says for each contract id and spec reference how it was shown, such as {"C1": "test_x.py covers it"}`,
  approve: (id) => `run \`bm next ${id} --approved "their words"\``,
  afterStart: (id) => `start a fresh agent that did not write the code, and give it that brief as its task. When it has handed in its verdict, run \`bm next ${id}\``,
  sameReviewer: (id, report) => `let the reviewer finish, or start a fresh agent with the same brief, ${briefOf(report)}. It hands in with \`bm verdict ${id} <file>\`; then run \`bm next ${id}\``,
  answer: (_id, agent) => THEIRS(agent),
  steer: THEIRS,
  stopFirst: (_id, agent) => `NEXT: ${THEIRS(agent)}`,
  takeOver: (id) => `run \`bm next ${id}\` again to do the work yourself, on the same branch`,
  replace: (id) => `run \`bm open\` for a package with "replaces": "${id}"`,
  giveUp: "tell the human what is in the way",
  reopen: "only the orchestrator can take that back. NEXT: tell the human what is in the way",
  noHighRisk: HIGH_RISK,
};
