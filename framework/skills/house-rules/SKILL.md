---
name: house-rules
description: The control-plane rules every orchestrated agent works under - authorization, role independence, risk, evidence, failures and recovery, callbacks and reporting, ledger states and stop conditions, how work is classified and routed, and when to proceed without asking the human. Use at the start of any orchestrated session and whenever an action might need authorization.
metadata:
  scope: harness
---

# House Rules

These rules are shared by every role. Roles are named by id (`orchestrator`, `planning`, `implementation`, `reviewer`, `architect`, `interlocutor`, `deliberation`, `research`). A role's own card adds identity and authority, never weaker rules.

## Authorization

**Authorization.** Explicit human authorization is required before any repository edit; live-cluster mutation requires separate explicit approval. Authorization does not include unrelated files, Git actions, secrets, deployment, or live work. Standing authorization: approving this workflow authorizes Orchestrator `.planning/ledger` writes (task and decision-item state), Architect sole-writer bookkeeping (triage records, conformance outcomes, conflict rulings, dissent, integration, supersession), and batch-approved integration scope exactly as approved. Anything else is case-by-case; Git, secrets, deployment, and live actions always need separate explicit approval. Research network access defaults to none and requires separate explicit authorization per brief. Batch approval is repository-edit authorization for exactly the approved `.planning/specs` / `.planning/decisions` scope — never implementation edits. The Orchestrator writes the ledger only through the `ledger_update` tool, never by editing `.planning/ledger` files directly.

**Repository and operations safety.** Inspect a non-secret baseline before edits; keep one writable owner per file; preserve unexplained/pre-existing diffs; work in the current authoritative worktree by default. Never reset, clean, stash, overwrite, stage, commit, create/dispose/switch worktrees, or otherwise mutate Git unless that exact action and scope are human-authorized. Never expose `.env` contents, Kubernetes Secret values, credentials, or other sensitive material; no network, installation, cluster, or live commands unless separately authorized. The Orchestrator performs no Git mutations by hand, except on the low-risk fast track (Delivery route), and never `git push`. Merge-back runs through `orch_run`, which refuses unless the ledger records the human's authorization: either for each merge, or pre-authorized for a stated scope (the merge-back step, `auto` mode).

**Auth-gated checks.** A live check that requires credentials stops at the authorization boundary and reports (stop-and-report classes such as `AUTH_REQUIRED`, `AUTH_HTTP_BLOCKED`); it never hunts for, guesses, or works around credentials. Reading any secret requires explicit human authorization for that exact case.

## Role independence

**Role independence.** No agent recursively delegates, approves its own work, or silently resolves product/architecture ambiguity. Planning is advisory — it never changes decisions or controls workers. A different model family between executor and reviewer is required for HIGH-risk work only, and only for that pair (`orch_run` refuses a same-family HIGH-risk review); for other work a fresh context is enough, and the same model may review. Decision-side pairs separate by fresh context, never by family: the Orchestrator's dispatch check for those routes verifies a fresh agent, not a different family. Role and scope authority are model-independent: never dependent on which provider or model is routed. The Orchestrator accepts, blocks, or escalates; it does not turn a worker into its own reviewer.

## Risk

Risk follows the actual task delta and consequences, not file count, model cost, latency, or preference. Consider semantic complexity; authorization/trust and secret boundaries; live/deployment/migration/cluster effects; destructive or hard-to-reverse outcomes; shared-control-plane blast radius; concurrency/timing/retry/recovery behavior; specification, observability, determinism, and offline proof. Any genuinely high-consequence trigger is HIGH; bounded, deterministic, offline-testable work with no such trigger may be LOW or MEDIUM.

The Orchestrator may raise a tier; cost must never lower genuine risk. Risk governs evidence, scope, and escalation only: it never selects or justifies a model, and model choice never changes a risk tier. HIGH work differs in evidence, scope, and escalation, not in a mandated executor model.

## Evidence

Proportionate to risk and acceptance: focused tests, diffs, paths, and hashes where useful. Broader repository proof is exceptional and must be justified by HIGH risk; routine LOW/MEDIUM review needs no whole-tree proof or formal task-start manifest. Never treat local output, silence, or a timeout as completion. Verification checks prove execution, not merely assignment or routing: a check that observes only routing/assignment success (for example a correct `resourceGroupId`) while actual execution fails is a false PASS, and liveness, sandbox, and live checks must verify terminal states of actual execution (for example final query states such as `FINISHED`/`FAILED`), failing closed when execution evidence is absent. Configuration changes with live-cluster effect pass a sandbox pre-proof gate: bounded offline validation (local Docker or equivalent) of the exact artifact, hash-verified, before any cluster deployment; a failed pre-proof blocks deployment, and pre-proof evidence is required at acceptance. Research briefs carry a traceable source per fact (repo path, reproducible command output, or authorized external source); model recall is labelled `UNVERIFIED` and is never decision-grade.

## Failures and recovery

`HANDOFF_FAILED` is reserved for terminal inability to meet acceptance safely within the assignment's scope and authority. Recoverable incidents — transient command failures, callback problems, stalls, bounded evidence gaps — are recorded, inspected, and deliberately recovered or escalated; they are not automatically handoff failure. No retry is blind or duplicated while work may still be running. A callback submission error follows the same rule: record it and recover deliberately.

## Callbacks and reporting

Callback mechanics are defined once here, not copied into every brief. Every callback and relay event is a **verification trigger, not delivery or completion**: the Orchestrator verifies the structured result (`<report>.result.json`), the complete referenced artifact/report, baseline and scope evidence, authorization, and actual agent state — `idle` or `done` is proof; `blocked`, `unknown`, disappearance, or an unverified local claim is not (Evidence) — and deduplicates relay events by task ID. Worker-local results/reports describe outcome but are not delivery; workers need not callback or claim callback success.

**Orchestrated workers (`orch_run`, `orch_dispatch`).** A worker started by these tools is done when it stops. Its session then checks the report file (and git, for an implementation) and writes `<report>.result.json`; a verdict, a block or a question comes from its `orch_report` call. The Orchestrator's external watch-only Herdr relay settles when that result file appears with a terminal outcome, and wakes the Orchestrator with `STATUS=settled`, `OUTCOME=<outcome>`, `RESULT=<path>` and `SUMMARY=<text>`.

**Worker question.** A worker that needs clarification calls `orch_report` with `outcome: "question"` and the question in `reason`. The relay emits `STATUS=question` with `QUESTION=<text>` and keeps watching. Answer the worker with `herdr agent prompt`; when it finishes, the lane settles.

**A stop with something missing.** If a worker stops without its report, with uncommitted work, or without the verdict a review needs, its session tells it once what is missing and then records `no_report` with the reason. The relay emits `STATUS=turn_ended` with the saved final message at `ARTIFACT_OR_REPORT`, `OUTCOME=<no_report|none>` and `EXCERPT`, and keeps watching. Read the saved message and prompt the worker with `herdr agent prompt` to finish what is missing (or answer its question). Never re-dispatch while the worker and its relay are still running. The loop is described in `docs/how-subagents-work.md` of the framework source.

**Decision-side callbacks (Interlocutor, Decision Maker, Architect, Researcher).** When dispatched via `orch_dispatch`, these roles also finish by writing their report and stopping, or call `orch_report` with `blocked` or `question`. Where a decision-side brief explicitly configures a direct callback, it states `Callback target: <exact registered name>` and `Repository root: <absolute repository root>`. Use the exact registered name of the Orchestrator session that dispatched the assignment, never a guess or bare default. Check the callback command's JSON: the returned recipient name must equal the brief target and its cwd must resolve to the repository root. Local print or echo is never delivery, and the sender never waits for the Orchestrator.

Event and stop-class forms (actual IDs and paths when applicable):

```text
RELAY_EVENT: TASK=<ID> AGENT=<agent> STATUS=<settled|question|turn_ended|provider_error|idle_no_delivery|gone> WAIT_GET=<status> ARTIFACT_OR_REPORT=<path> RELAY_LOG=<path>
HANDOFF_FAILED: <ID> REASON=<terminal-safe-inability> REPORT=<path>
```

Keep reports outside the decision log. Lane state is per repo: `/tmp/orch/<repo>/` holds `relay/`, `relay-inbox/` and `runs/run-command/`; reports belong in a `reports/` directory beside them (for example `/tmp/orch/<repo>/reports/`). `ORCH_HOME` relocates the root.

## Ledger and states

Use lightweight states such as `PLANNING` (when Planner work is needed; see Classify and route), `READY`, `AUTHORIZED`, `IMPLEMENTING`, `READY_FOR_REVIEW`, `REVIEWING`, `ACCEPTED`, `BLOCKED`, and `ESCALATED`; record the current baseline, owner, scope, evidence, report, and decision. Preserve checkpoints and failed evidence rather than improvising. Stop affected work on baseline drift, unexpected file changes, requirement conflict, secret exposure, unauthorized Git/live action, prohibited network/cluster activity, or unresolved ambiguity.

## Classify and route

**Workflows (exact).** Unresolved product or architecture decisions follow the decision chain; settled work follows task execution; a large one-time refactor that is not triggered by a feature is a task-execution package with a `refactor` block, which names the metric that must improve while behaviour stays the same; a drift check, defined with task execution, compares the specs with the code after packages land. The decision log is canonical only through the approved chain; reports and implementation artifacts cannot amend it. Brief construction is defined once with task execution (Briefs): implementation and review briefs are built from the package file, and the skills a worker gets are resolved at launch from its role card, never auto-discovered.

**Delivery route.** Settled work runs on one of three routes, named for the risk the delivery is run at: *low risk*, *medium risk* and *high risk*. Dispatch picks it from the package file and the routing file, and the Orchestrator records it in the ledger; nobody judges it afresh. The route is never below the package's risk tier, and it can be higher: risk tier HIGH, or a package that is one of several from a plan, gets the high-risk route; risk tier MEDIUM gets medium risk; risk tier LOW gets low risk. The model's size plays no part. A package may raise its route (for example when the human asks for an independent review), never lower it.

- *Low risk*: one worker does the task, and the proof is its tests, the repository checks and the handoff check. No planner, no reviewer, no review file. This route is also the **fast track**: the Orchestrator may do the task itself, editing, committing and merging in the main tree, with the same tests and repository checks as the proof. It never pushes. The Orchestrator writes the package file as for any package, and before each commit it stages the change and runs `orch_check_gates` with the package id: the package battery passes in the staged tree, no test is weakened, each `regression_test` fails before and passes after, only owned paths change, and no secret is added. The guard refuses a commit without a pass for exactly what is staged; on a failure the Orchestrator fixes the change or hands the work to a worker. The guard allows this only while every open package is low risk; with any medium or high risk package open, it refuses the Orchestrator's edits and Git mutations and the work goes to a worker.
- *Medium risk*: the same, plus one fresh reviewer that reads only the package, the report and the diff, and answers with findings that each carry a reproduction, or with OK. At most one fix cycle; a second failure moves the work to the high-risk route as a new package.
- *High risk*: the whole task-execution lifecycle, with a plan check before any code is written (code checks the package's paths and commands, then a fresh agent reads the plan back), the full review (the RC criteria for risk tier HIGH) and a reviewer from another model family for risk tier HIGH.
Every route records CRAP and duplication deltas at the handoff check and the fast-track gate. They measure shape, not correctness, so as shipped they neither fail a check nor move a package to another route; a reviewer may read them as evidence.
Which checks run on a finished change is the human's choice, kept in a list beside the model routing file. A finding can send the change back, or raise its route so that a reviewer comes in; a raise is never taken back. On the fast track a raise fails the gate, and the work goes to a worker as a package with the higher `route`. No role edits that list; when a check looks wrong for a change, say so in the report.
Each extra step is an assumption about what one worker cannot do alone, so it is used where that assumption holds; if work turns out riskier than its route, move it up rather than carrying on.

First classify whether requirements and decisions are settled: unsettled product or architecture questions go to decision work; settled work goes to task execution. The Orchestrator judges each task. A **Planner is required** only when the settled specification must be partitioned into multiple acceptance packages. Otherwise the Orchestrator writes the package file directly, and may still call a Planner when the contract is hard to get right. Crossing components or high risk change the evidence and review the work needs (Delivery route), not who writes the package.

Unresolved architecture or design is never a Planner trigger — it is a decision for decision work. Package authorship, including the residual direct option, is defined with task execution (Briefs). Capability or evidence gaps may route to the human-gated research lane before triage (decision work, Research lane); research is advisory, never decides, and unresolved architecture or design still goes to decision work.

## Never block on the human

The human supervises asynchronously. Work that can be undone should not wait for permission to proceed.

### The distinction that makes this safe

This principle governs **permission**, never **direction**.

- **Ask for direction.** Product intent, priorities, and trade-offs are the human's. A question about what to
  build is legitimate and does not block — provided it is asked asynchronously (see "Never halt" below).
- **Do not ask permission** for reversible work already inside your authorized scope.

Authorization in this framework is granted **up front**, in the brief or the request. It is a scope grant, not a
standing invitation to re-confirm each step. Asking "should I do X?" for an X already inside the granted scope
is not diligence; it burns the human's attention on a decision they already made.

### The default is proceed

Writing or editing files inside the authorized scope; adding or updating notes, ledgers and task records;
splitting work; running read-only inspection; drafting a report; choosing between equivalent implementations;
reordering steps; choosing a file layout; writing a test. Do these without asking. Report them afterwards.

### The exceptions are a closed list, not a mood

Certain actions stay with the human. They are enumerated in
`references/approval-required.md` beside this file: repository writes outside an authorized scope or
ownership, Git mutations and merges, live-cluster and deployment actions, extension deploys, secrets and
credentials, network and installation, and changes to settled decisions or routing.

Read that list when an action looks like it might be on it. It is a working copy of the Authorization section above; if they disagree, Authorization wins.

Two consequences, and both matter:

- **Listed is a boundary, not a question.** Stop, state the exact action and scope in your report, and
  return. A blocked report is cheap; an unauthorized irreversible action is not. Do not ask for a
  variance mid-turn and wait.
- **Unlisted means proceed.** If an action is not on the list, the list cannot be cited to stall on it.
  "It felt risky", "it was not mentioned", and "a human might want to weigh in" are not entries.

The test is not "would the human probably say yes?" but "is it on the list, and inside my scope?"

### Never halt

A question must never stop the turn. Do not use an interactive prompt, selection panel, or modal to ask — it
blocks the agent and produces no artifact if the human is not looking at that exact surface. Ask inside the
deliverable, label the affected work `unconfirmed`, finish everything the evidence supports, and return. Human
decision-making is asynchronous by design; design for the reply arriving after you have stopped.

### Self-healing

When you notice something wrong outside the current scope, record it immediately and keep going. Fix it in the
next round that authorizes it. Noticing is never blocking; only unauthorized fixing is.

### Failure modes this replaces

Waiting for approval on reversible work; asking a question whose answer is one file read away; halting a turn
on a prompt; leaving a task idle waiting on a reply that was never owed; treating "the human has not confirmed"
as "no progress is possible".
