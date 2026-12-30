/** The Orchestrator's tools for packages: bm_open, bm_next and bm_check_specs. */

import { existsSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { StringEnum } from "@earendil-works/pi-ai";
import { Type } from "typebox";
import { ORCHESTRATOR } from "./caller.ts";
import { absolute, packageHelper, runHelper, shOk } from "./commands.ts";
import type { Dispatch, Sighting } from "./lanes.ts";
import { launchWorker } from "./launch-worker.ts";
import { agentLookup, isWaitingForCommand, relayAlive } from "./live-workers.ts";
import { resultPathFor } from "./orch-report.mjs";
import { continuePackage, openWork, type Hands } from "./package-commands.ts";
import { relayPath, startRelay, writeRelay } from "./relay-files.ts";
import { saveRequest, wordsOf } from "./request.ts";
import { orchestratorOnly } from "./run-identity.mjs";
import { freshResult } from "./session-turn.mjs";

const SPEC_REFS_RELATIVE = ".planning/orch/roles/check_spec_refs.py";

/** herdr's word for a worker, and its result. The Orchestrator's own work has no agent to ask about. */
async function seeWorker(pi: ExtensionAPI, cwd: string, worker: Dispatch): Promise<Sighting> {
  const result = freshResult(resultPathFor(absolute(cwd, worker.report)), worker.armedAt)?.result ?? null;
  if (worker.own) return { agent: "own", result };
  const found = await agentLookup(pi, worker.agent);
  if (found.state === "unknown") throw new Error(`herdr did not say whether ${worker.agent} is there: ${found.detail}. Call again.`);
  if (found.state === "absent") return { agent: "gone", result };
  // Idle while its own long command runs is still at work, unless it asked or reported something.
  return { agent: !result && isWaitingForCommand(cwd, found.agent) ? "working" : found.agent.agent_status ?? "unknown", result };
}

/** What the package commands need from this session: the helpers, herdr and the relay. */
function hands(pi: ExtensionAPI, ctx: ExtensionContext): Hands {
  const cwd = ctx.cwd;
  return {
    caller: ORCHESTRATOR,
    helper: packageHelper(pi, ctx),
    see: (worker) => seeWorker(pi, cwd, worker),
    async start(id, a) {
      const started = await launchWorker(pi, ctx, {
        role: a.work === "implementation" ? "implementation" : "reviewer",
        readback: a.work === "readback" || undefined,
        package: id,
        agent: a.agent,
        relayTask: a.task,
        tabLabel: a.tabLabel,
        reportPath: a.report,
        fixCycle: a.fixCycle,
        findings: a.findings,
        takesBase: a.takesBase,
      });
      return started.content[0].text;
    },
    async tell(worker, message) {
      // A relay that ended with the last result is armed again; a live one keeps watching.
      const alive = await relayAlive(pi, relayPath(cwd, worker.task));
      const script = alive ? null : writeRelay(cwd, { agent: worker.agent, task: worker.task, report: absolute(cwd, worker.report) });
      await shOk(pi, "herdr", ["agent", "prompt", worker.agent, message]);
      if (script) startRelay(script);
    },
  };
}

export function registerPackageTools(pi: ExtensionAPI) {
  pi.registerTool({
    name: "bm_open",
    label: "Open package",
    description:
      "Open a package of work. You give what needs judgment; code fills in the id, base, branch, report path, dates and commits, " +
      "and adds the repository's own commands that concern owned_paths. It tries the commands on the base branch first, so a command " +
      "that can never work is refused before any work starts. It writes the package file and the first ledger section, and says which route the package gets. " +
      "To correct an open package, set replaces to its id and give only the fields that change: the work done so far goes along and the old package is closed.",
    promptSnippet: "Open a package from its goal, risk answers, files and claims; code fills in the rest",
    promptGuidelines: [
      "Open every piece of work with bm_open, also work you will do yourself, then call bm_next with the id it returns.",
      "A contract row says one thing that will be true when the work is done, and what will show it.",
      "Give bm_open regression_test only for a bug fix: a command that fails on the code as it is now and passes once it is fixed. Inline python or node code that passes on base is refused; other passing commands are noted.",
    ],
    parameters: Type.Object({
      objective: Type.Optional(Type.String({ description: "What the work is for, in one sentence" })),
      risk_answers: Type.Optional(
        Type.Record(
          Type.String(),
          Type.Object({
            answer: StringEnum(["yes", "no"]),
            quote: Type.Optional(Type.String({ description: "For a yes: one short piece of the task, copied word for word, that makes it a yes" })),
          }),
          {
            description:
              "One answer, by name, to each of this repository's risk questions (`questions` in .planning/orch/roles/checks.yaml: read them first) and to these two. " +
              "exact_result: Does the task state the exact result it wants, such as an example input with its output, or an exact rule for every case it mentions? " +
              "one_place: Does the task change what the program does in only one function or one command? " +
              "Code sets the risk from the answers. Answer about the work the task describes, not about programs in general",
          },
        ),
      ),
      owned_paths: Type.Optional(Type.Array(Type.String(), { description: "Files or folders this work may change, tests included" })),
      contract: Type.Optional(
        Type.Array(
          Type.Object({
            id: Type.Optional(Type.String({ description: "Leave out: C1, C2, ... are filled in" })),
            claim: Type.String({ description: "What will be true when the work is done" }),
            evidence: Type.String({ description: "What will show it: a test, a command or an output" }),
            regression_test: Type.Optional(Type.String({ description: "Bug fix only: a command that fails before the fix and passes after it; inline python or node code that passes on base is refused" })),
          }),
        ),
      ),
      specs: Type.Optional(Type.Array(Type.String(), { description: "Spec sections this work implements, as <file>#<heading>. Give either this or specs_none" })),
      specs_none: Type.Optional(Type.String({ description: "Needed when you give no specs: why no spec section covers this work" })),
      checks: Type.Optional(Type.Array(Type.String(), { description: "Commands that must pass on the result, besides the `commands` in .planning/orch/roles/checks.yaml that concern owned_paths. Needed when that file lists none and no package was merged yet" })),
      refactor: Type.Optional(
        Type.Object(
          {
            metric: Type.String({ description: "What gets better, such as lines" }),
            measure: Type.String({ description: "Command that prints that number" }),
            direction: Type.Optional(StringEnum(["lower", "higher"], { description: "Which way is better; lower when left out" })),
            golden: Type.Optional(Type.Array(Type.String(), { description: "Commands whose output must be the same before and after. Not test commands, whose output changes with every added test: those go in checks" })),
          },
          { description: "Only when behaviour must stay the same" },
        ),
      ),
      replaces: Type.Optional(Type.String({ description: "Id of the open package this one corrects; its other fields are copied" })),
      id: Type.Optional(Type.String({ description: "Only when the task already has an id; otherwise the next free one is used" })),
      route: Type.Optional(StringEnum(["low-risk", "medium-risk", "high-risk"], { description: "Only to ask for a stricter route than the answers give" })),
      plan: Type.Optional(Type.String({ description: "Path of the plan this package is one part of" })),
      protected_paths: Type.Optional(Type.Array(Type.String(), { description: "Files inside owned_paths that must not change" })),
      tests_may_change: Type.Optional(Type.Array(Type.String(), { description: "Existing test files that may lose or change assertions" })),
      skills: Type.Optional(Type.Array(Type.String(), { description: "Extra skills for the worker" })),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      const words = wordsOf(ctx.sessionManager.getBranch());
      const { id, text } = await openWork(ctx.cwd, words, params, hands(pi, ctx));
      return { content: [{ type: "text", text }], details: { id } };
    },
  });

  pi.registerTool({
    name: "bm_check_specs",
    label: "Check spec references",
    description:
      "Check that every file path and symbol cited in .planning/specs and docs/SPEC.md still exists in the repo. " +
      "First layer of the drift check; writes the result as a Markdown file and lists each missing reference.",
    promptSnippet: "Find spec references to files and symbols that no longer exist",
    promptGuidelines: [
      "Run bm_check_specs when a batch of packages reaches INTEGRATED or when the human asks for a drift check, before dispatching the researcher with check-drift.",
    ],
    parameters: Type.Object({
      out: Type.Optional(Type.String({ description: "Result file, relative to the repo (default .planning/drift/<today>-refs.md)" })),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx: ExtensionContext) {
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      const today = new Date();
      const day = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
      const out = params.out ?? `.planning/drift/${day}-refs.md`;
      const result = await runHelper(pi, ctx, SPEC_REFS_RELATIVE, ["--out", out]);
      if (result.code === 2) throw new Error((result.stderr || result.stdout).trim() || "spec reference check refused");
      return {
        content: [{ type: "text", text: (result.stdout + result.stderr).trim() }],
        details: { missing: result.code === 1, code: result.code, out },
      };
    },
  });

  pi.registerTool({
    name: "bm_next",
    label: "Run package",
    description:
      "Take a package to its next stop. One call reads the package's record and does every step that is open: start the read-back, executor, " +
      "reviewer or fix cycle; run the handoff check; record the reviewer's verdict; write the ledger sections; merge into the base once the human approved it. " +
      "It works out the names, paths, cycle number and findings itself. It returns when a worker is busy or a decision is needed, and says what to do next. " +
      "With self: true you do low-risk work yourself instead of a worker, and shown hands it in; the checks are the same. " +
      "It never pushes, and it never merges without the human's approval. Safe to call again: finished steps are not repeated.",
    promptSnippet: "Start or continue a package: workers, checks, fix cycles, ledger and merge in one call",
    promptGuidelines: [
      "Call bm_next with the package id once the package is open, and again each time one of its workers reports. Do not run those checks, write those ledger sections, commit or merge by hand.",
      "To do low-risk work yourself, call bm_next with self: true. It names the folder to edit in. When the work is done, call it again with shown: for each contract id and spec reference, how it was shown.",
      "Calling bm_next accepts what the worker reported if the checks pass, so read the report, read-back or review first.",
      "Pass bm_next mergeApproval only with the human's own words that approve this merge, from the task or a later message. If they have not approved it, leave it out: the package is accepted and waits. When bm_next says the code changed after their approval, tell them what changed and wait for new words.",
      "Pass bm_next message to answer a worker's question or to tell a stopped worker how to go on. On a merge CONFLICT, tell the executor to resolve it; never resolve it by discarding a side.",
    ],
    parameters: Type.Object({
      id: Type.String({ description: "Package id, as in .planning/ledger/<id>.package.yaml" }),
      mergeApproval: Type.Optional(Type.String({ description: "The human's own words that approve this merge; recorded in the ledger" })),
      message: Type.Optional(Type.String({ description: "For the package's worker that asked something or stopped: the answer or instruction" })),
      self: Type.Optional(Type.Boolean({ description: "true: you do this low-risk work yourself. false: hand work you started yourself to a worker" })),
      shown: Type.Optional(
        Type.Record(Type.String(), Type.String(), {
          description: "Hands in your own work: how each claim was shown, by contract id and spec reference, such as {\"C1\": \"test_calc.py adds 1, 2 and 3\"}. Add \"doubt\" for anything you are not sure of",
        }),
      ),
    }),
    async execute(_id, params, signal, _onUpdate, ctx: ExtensionContext) {
      if (signal?.aborted) throw new Error("cancelled before it started");
      const refusal = orchestratorOnly(pi);
      if (refusal) throw new Error(refusal);
      // A package file the Planner wrote did not come through bm_open.
      if (existsSync(join(ctx.cwd, ".planning", "ledger", `${params.id}.package.yaml`))) {
        saveRequest(ctx.cwd, params.id, wordsOf(ctx.sessionManager.getBranch()));
      }
      const { outcome, text } = await continuePackage({ cwd: ctx.cwd, ...params }, hands(pi, ctx));
      return { content: [{ type: "text", text: `${outcome}: ${text}` }], details: { outcome } };
    },
  });
}
