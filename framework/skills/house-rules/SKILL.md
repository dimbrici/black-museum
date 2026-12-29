---
name: house-rules
description: The control-plane rules every orchestrated agent works under - authorization, role independence, risk, evidence, failures and recovery, callbacks and reporting, ledger states and stop conditions, how work is classified and routed, and when to proceed without asking the human. Use at the start of any orchestrated session and whenever an action might need authorization.
metadata:
  scope: harness
---

# House Rules

These rules are shared by every role. Roles are named by id (`orchestrator`, `planning`, `implementation`, `reviewer`, `architect`, `interlocutor`, `deliberation`, `research`). A role's own card adds identity and authority, never weaker rules.

## Authorization

**Authorization.** Explicit human authorization is required before any repository edit; live-cluster mutation requires separate explicit approval. Authorization does not include unrelated files, Git actions, secrets, deployment, or live work. Standing authorization: approving this workflow authorizes Orchestrator `.planning/ledger` writes (task and decision-item state), Architect sole-writer bookkeeping (triage records, conformance outcomes, conflict rulings, dissent, integration, supersession), and batch-approved integration scope exactly as approved. Anything else is case-by-case; Git, secrets, deployment, and live actions always need separate explicit approval. Research network access defaults to none and requires separate explicit authorization per brief. Batch approval is repository-edit authorization for exactly the approved `.planning/specs` / `.planning/decisions` scope — never implementation edits. The ledger is written only by `orch_open`, `orch_run` and, for notes and decisions, `ledger_update`; never by editing `.planning/ledger` files directly.

**Repository and operations safety.** Inspect a non-secret baseline before edits; keep one writable owner per file; preserve unexplained/pre-existing diffs; work in the current authoritative worktree by default. Never reset, clean, stash, overwrite, stage, commit, create/dispose/switch worktrees, or otherwise mutate Git unless that exact action and scope are human-authorized. Never expose `.env` contents, Kubernetes Secret values, credentials, or other sensitive material; no network, installation, cluster, or live commands unless separately authorized. The Orchestrator performs no Git mutations by hand: `orch_run` commits and merges, and only the human pushes. Merge-back runs through `orch_run`, which refuses unless the ledger records the human's authorization: either for each merge, or pre-authorized for a stated scope (the merge-back step, `auto` mode).

**Auth-gated checks.** A live check that requires credentials stops at the authorization boundary and reports (stop-and-report classes such as `AUTH_REQUIRED`, `AUTH_HTTP_BLOCKED`); it never hunts for, guesses, or works around credentials. Reading any secret requires explicit human authorization for that exact case.

## Role independence

**Role independence.** No agent recursively delegates, approves its own work, or silently resolves product/architecture ambiguity. Planning is advisory — it never changes decisions or controls workers. A different model family between executor and reviewer is required for HIGH-risk work only, and only for that pair (`orch_run` refuses a same-family HIGH-risk review); for other work a fresh context is enough, and the same model may review. Decision-side pairs separate by fresh context, never by family: the Orchestrator's dispatch check for those routes verifies a fresh agent, not a different family. Role and scope authority are model-independent: never dependent on which provider or model is routed. The Orchestrator accepts, blocks, or escalates; it does not turn a worker into its own reviewer.

## Risk

Yes/no questions about the change the task asks for set the risk tier. Nobody picks a tier by feel. `orch_open` takes the answers as `risk_answers`, by name:

- **The repository's risk questions** are a list the human keeps; `orch_open` says where it is. Read it before you open a package. The highest yes sets the tier.
- **Two questions about simple work** are the same everywhere: `exact_result` (does the task state the exact result it wants, such as an example input with its output, or an exact rule for every case it mentions?) and `one_place` (does the task change what the program does in only one function or one command?).

Without a yes to a risk question, the tier is LOW when both simple answers are a yes, and MEDIUM otherwise: a task that no question foresaw gets a reviewer.

Answer about the work the task describes, not about programs in general. A yes quotes one short piece of the task, word for word. For the two simple questions code looks the quote up in the human's messages and the cited specs. No role edits the list.

The human may ask for a stricter route at any time (`route`). Nothing lowers a tier, neither cost nor a corrected package. Risk governs evidence, scope, and escalation only: it never selects or justifies a model, and model choice never changes a risk tier. HIGH work differs in evidence, scope, and escalation, not in a mandated executor model.

## Evidence

Proportionate to risk and acceptance: focused tests, diffs, paths, and hashes where useful. Broader repository proof is exceptional and must be justified by HIGH risk; routine LOW/MEDIUM review needs no whole-tree proof or formal task-start manifest. Never treat local output, silence, or a timeout as completion. Verification checks prove execution, not merely assignment or routing: a check that observes only routing/assignment success (for example a correct `resourceGroupId`) while actual execution fails is a false PASS, and liveness, sandbox, and live checks must verify terminal states of actual execution (for example final query states such as `FINISHED`/`FAILED`), failing closed when execution evidence is absent. Configuration changes with live-cluster effect pass a sandbox pre-proof gate: bounded offline validation (local Docker or equivalent) of the exact artifact, hash-verified, before any cluster deployment; a failed pre-proof blocks deployment, and pre-proof evidence is required at acceptance. Research briefs carry a traceable source per fact (repo path, reproducible command output, or authorized external source); model recall is labelled `UNVERIFIED` and is never decision-grade.

## Failures and recovery

`HANDOFF_FAILED` is only for work that can never meet acceptance safely within its scope and authority. A failed command, a stall, a callback error or a missing piece of evidence can be recovered: record it, inspect it, then recover or escalate on purpose. Never retry blindly, or while the work may still be running.

## Callbacks and reporting

Every callback and relay event means "go and look", not "done". Before acting on one, the Orchestrator reads the result file and the whole report, and checks baseline, scope, authorization and the agent's actual state: `idle` or `done` is proof; `blocked`, `unknown`, a vanished agent or an unverified claim is not. The same task can produce an event twice.

**Orchestrated workers (`orch_run`, `orch_dispatch`).** A worker is done when it stops. Its session writes `<report>.result.json`; a verdict, a block or a question comes from its `orch_report` call. A relay watches the worker and wakes the Orchestrator:

- `settled`: the result is there, with its `OUTCOME`.
- `question`: the worker needs an answer.
- `turn_ended`: it stopped with something missing, although its session told it once what. Read the saved message at `ARTIFACT_OR_REPORT`.

Answer a question, or tell a stopped worker how to go on, with `message` on `orch_run` for a package's worker and with `herdr agent prompt` for any other. Never start a second worker while the first and its relay still run.

**Decision-side callbacks (Interlocutor, Decision Maker, Architect, Researcher).** These roles finish the same way. Only when a brief states a `Callback target:` and a `Repository root:` does the worker also call back: it uses that exact name, and checks in the command's JSON that the recipient and its cwd match the brief. It never waits for the Orchestrator.

Event and stop-class forms (actual IDs and paths when applicable):

```text
RELAY_EVENT: TASK=<ID> AGENT=<agent> STATUS=<settled|question|turn_ended|provider_error|idle_no_delivery|gone> WAIT_GET=<status> ARTIFACT_OR_REPORT=<path> RELAY_LOG=<path>
HANDOFF_FAILED: <ID> REASON=<terminal-safe-inability> REPORT=<path>
```

Keep reports outside the decision log. Lane state is per repo: `/tmp/orch/<repo>/` holds `relay/`, `relay-inbox/` and `runs/run-command/`; reports belong in a `reports/` directory beside them (for example `/tmp/orch/<repo>/reports/`). `ORCH_HOME` relocates the root.

## Ledger and states

The states are defined with task execution (States and task ledger). Record the current baseline, owner, scope, evidence, report and decision, and keep checkpoints and failed evidence. Stop affected work on baseline drift, unexpected file changes, requirement conflict, secret exposure, unauthorized Git or live action, prohibited network or cluster activity, or unresolved ambiguity.

## Classify and route

**Workflows (exact).** Unresolved product or architecture decisions follow the decision chain; settled work follows task execution; a large one-time refactor that is not triggered by a feature is a task-execution package with a `refactor` block, which names the metric that must improve while behaviour stays the same; a drift check, defined with task execution, compares the specs with the code after packages land. The decision log is canonical only through the approved chain; reports and implementation artifacts cannot amend it. Brief construction is defined once with task execution (Briefs): implementation and review briefs are built from the package file, and the skills a worker gets are resolved at launch from its role card, never auto-discovered.

**Delivery route.** Settled work runs on one of three routes, named for the risk the delivery is run at: *low risk*, *medium risk* and *high risk*. Dispatch picks it from the package file, and the Orchestrator records it in the ledger; nobody judges it afresh. The route is never below the package's risk tier, and it can be higher: risk tier HIGH, or a package that is one of several from a plan, gets the high-risk route; risk tier MEDIUM gets medium risk; risk tier LOW gets low risk. Low-risk work that turns out to change the program in more than one file moves to medium risk. A package that may change a path the human marked as sensitive starts on the route that path asks for. A package may raise its route (for example when the human asks for an independent review), never lower it.

- *Low risk*: no plan and no contract rows. A worker does the task from the human's own words, or the Orchestrator does it itself (`orch_run` with `self: true`), and the proof is its tests, the repository checks and the handoff check. No planner, no reviewer, no review file. Both work in the package's own folder and pass the same checks. The guard lets the Orchestrator edit only in the folder of a package it does itself; every other edit and every Git change is refused.
- *Medium risk*: the same, plus one fresh reviewer that tries to break the change against the human's words and the contract, and answers with findings that each carry a failing test, or with OK. Code runs those tests. At most one fix, and a recheck of that fix alone; when that fails too, the human decides.
- *High risk*: the whole task-execution lifecycle, with a plan check before any code is written (code checks that the paths and commands it names exist, and a fresh reader looks once for cases the plan misses, without a right to reject it), the same review as medium risk, and a reviewer from another model family for risk tier HIGH.
Every route records CRAP and duplication deltas at the handoff check. They measure shape, not correctness, so as shipped they neither fail a check nor move a package to another route; a reviewer may read them as evidence.
Which checks run on a finished change is the human's choice, kept in a list beside the model routing file. A finding can send the change back, or raise its route so that a reviewer comes in, also on work the Orchestrator did itself; a raise is never taken back. No role edits that list; when a check looks wrong for a change, say so in the report.
Each extra step is an assumption about what one worker cannot do alone, so it is used where that assumption holds; if work turns out riskier than its route, move it up rather than carrying on.

First classify whether requirements and decisions are settled: unsettled product or architecture questions go to decision work; settled work goes to task execution. The Orchestrator judges each task. A **Planner is required** only when the settled specification must be partitioned into multiple acceptance packages. Otherwise the Orchestrator opens the package itself with `orch_open`, and may still call a Planner when the contract is hard to get right. Crossing components or high risk change the evidence and review the work needs (Delivery route), not who writes the package.

Unresolved architecture or design is never a Planner trigger — it is a decision for decision work. Package authorship, including the residual direct option, is defined with task execution (Briefs). Capability or evidence gaps may route to the human-gated research lane before triage (decision work, Research lane); research is advisory, never decides, and unresolved architecture or design still goes to decision work.

## Never block on the human

The human supervises asynchronously. Work that can be undone should not wait for permission to proceed.

### The distinction that makes this safe

- **Ask for direction.** Product intent, priorities and trade-offs are the human's. Ask, but asynchronously (Never halt).
- **Do not ask permission** for reversible work inside your authorized scope. Authorization is granted up front, in the brief or the request, and is not re-confirmed step by step.

### The default is proceed

Editing files inside the authorized scope, updating notes and task records, splitting or reordering work, read-only inspection, drafting a report, choosing between equivalent implementations or a file layout, writing a test: do these without asking, and report them afterwards.

### The exceptions are a closed list, not a mood

Certain actions stay with the human. They are enumerated in
`references/approval-required.md` beside this file: repository writes outside an authorized scope or
ownership, Git mutations and merges, live-cluster and deployment actions, extension deploys, secrets and
credentials, network and installation, and changes to settled decisions or routing.

Read that list when an action looks like it might be on it. It is a working copy of the Authorization section above; if they disagree, Authorization wins.

- **Listed is a boundary, not a question.** Stop, state the exact action and scope in your report, and return. Do not ask for a variance mid-turn and wait.
- **Unlisted means proceed.** "It felt risky" and "a human might want to weigh in" are not entries.

### Never halt

A question never stops the turn, so never use an interactive prompt, selection panel or modal. Ask inside the deliverable, label the affected work `unconfirmed`, finish everything the evidence supports, and return.

### Self-healing

When you notice something wrong outside the current scope, record it and keep going. Fix it in the round that authorizes it.
