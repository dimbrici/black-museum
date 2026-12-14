---
name: deliver-task
description: Delivery of settled work - planning briefs, executor start, independent review, the bounded fix loop, acceptance and merge-back, ledger states, and a refactor variant for standalone behaviour-preserving refactors. Use for any settled task.
metadata:
  scope: harness
---

# Deliver Task

Settled work only. Unsettled questions go to decision work first.
Control-plane invariants (authorization, risk; routing stays with the Orchestrator) live in the `house-rules` skill (`.planning/orch/skills/house-rules/SKILL.md`).
This skill defines the Architect's work with the Planner and execution packages.
Standalone, non-feature refactors — large one-time structural changes not triggered by a feature — follow the Refactor variant below, which reuses this lifecycle's roles, review contract,
ledger, and correction loop.

This lifecycle is the high-risk route (`house-rules`, Classify and route, Delivery route); the medium-risk route uses parts of it. `orch_dispatch` reports each package's route, and the Orchestrator records it in the ledger with the `IMPLEMENTING` section. Low-risk work skips review: one worker does the task, and it goes from `IMPLEMENTING` straight to `ACCEPTED` once the tests and repository checks named in its report have passed and `orch_check_handoff` says ready, which includes the report's Spec coverage section (Briefs). The ledger links that report as the evidence. Medium-risk work gets one checked review (Review) and at most one fix cycle; it never enters the RC criteria or a second cycle.

## Plan

The Planner is required under `house-rules`, Classify and route. Authorship and defective-package rework follow Briefs below. The Orchestrator supplies intent and evidence pointers.

The planner partitions the settled specification (`.planning/specs`, produced by the decision workflow) into acceptance packages (Plan, step 1): each package the smallest slice that is independently useful, testable, and reviewable — small enough for the assigned executor route to deliver, big enough to be worth a review. Executor capability constrains package granularity only, not acceptance criteria, risk tier, or evidence. Where granularity and risk conflict, risk and the settled spec win. It never lowers the acceptance bar, which is fixed by the settled spec. The planner records the breakdown in a plan report (working artifact under the reports convention, cross-linked by ID; never canonical), surfaces spec doubt instead of improvising, and never redesigns.

**Spec-doubt sessions.** If the planner spots spec drift or ambiguity, the Orchestrator convenes a bounded session between planner and architect: one round per issue. The planner folds clarifications back into the plan report before any dispatch. The outcome is recorded as clarification (plan report updated; specs, decision log, and ledger unchanged — proceed) or as a genuinely new decision, which enters the Question Pool for normal triage — never bypassing it. The planner never improvises scope or design. The Orchestrator facilitates and records; it does not judge content.

### Package sizing

**Step 1. Size the package.** Review occurs once per coherent acceptance package, not once per executor checkpoint. A package ends at the smallest independently useful exercised behavior boundary — not an internal helper, file, or checkpoint — and may contain related executor checkpoints under one objective, authorization, risk, and ownership. There is no fixed file or task minimum; the package takes its highest actual consequence/risk.

**Step 2. Include the first consumer.** When a helper, abstraction, schema, or foundation has a known first consumer, include that first integration in the same package whenever objective, authorization, ownership, dependencies, and reviewability permit; if the next package would mostly repeat the same behavioral tests or assumptions, merge them. The step-1 "smallest independently useful" boundary governs any merge-or-split call.

**Step 3. Split when required.** Split for an unresolved decision, different authorization or ownership, live action, separate security boundary, substantially different objective, or loss of executor/reviewer comprehensibility.

**Step 4. Keep the package provisional.** The executor keeps focused tests and boundaries green at checkpoints, but the package remains provisional until review. Review immediately before handoff to another owner, package, or downstream consumer — never between a foundation and its first integration inside one package (step 2) — or when a shared interface, HIGH risk, live/deployment/security/privacy/identity/authorization, concurrency/retry/cancellation/recovery, scope, or design boundary is crossed.

## Briefs

Workers do not read this skill. `orch_dispatch` builds each implementation and review brief from the package file and the worker text in `fragments/`: the package fields first, then `fragments/implementation.md` (with `fragments/implementation-fix.md` in a fix cycle) or, by delivery route, `fragments/review-checked.md` (medium risk) or `fragments/review.md` (high risk, with `fragments/review-full.md` for risk tier HIGH). A low-risk package gets no review brief: the build refuses one. Nobody hand-writes a task or review brief; the Orchestrator writes the package file, and the build refuses a package with a missing or invalid field. This covers execution-lane briefs only; the Planner brief keeps its template (`templates/plan-brief.md`), and decision-side briefs are unchanged.

**Authorship.** When the trigger in `house-rules`, Classify and route holds, the Planner authors the package files, one per package, with the plan report. Otherwise the Orchestrator writes the package file directly, and may still call a Planner when the contract is hard to get right. Short duration or small effort never overrides the trigger.

**Gate.** Code checks a package file's fields and spec references when it is created and again when a brief is built. The Orchestrator still reads a Planner-authored package's objective and contract rows against the settled spec and passes it or rejects it back with a reason; it never rewrites it. For its own package, the same reading is a self-check before dispatch, not acceptance of the work.

**Defective packages.** A package file is written once, so a deficient one is never patched in place. If the self-check shows the work is not clear and bounded, a Planner trigger holds. A direct package found deficient after dispatch goes to a Planner, who writes a new package id; the Orchestrator records the wrong call to skip the Planner in the ledger. An Executor's `BRIEF_REJECTED`, a Reviewer finding traced to the contract, or the Orchestrator's own discovery can each start this path. Unresolved design returns to the decision workflow, and a contract defect never enters a correction cycle.

**Corrections.** A fix cycle is dispatched with the same package, the cycle number and the recorded findings: the built brief adds `fragments/implementation-fix.md` with the findings path, and nothing else. A re-review is built the same way with the findings path, which adds `fragments/review-recheck.md`. Human authorization boundaries, independent review and, for HIGH-risk work, family separation at dispatch are unchanged.

**Never in a package file:** routing, model, provider or family content; hand-typed commit hashes (the reviewer captures the commit itself, and a mismatch with the report is baseline drift); verdict language or expected findings; refusal authority on routing grounds; anything that overrides executor worktree isolation or reviewer read-only.

Briefs stay concise: commands may be chosen within the authorized scope and recorded in the report; architecture is settled by the human-facing workflow. Before dispatch, the Orchestrator verifies baseline, scope, authorization, risk route, acceptance criteria, and provider readiness (Routing in the main document). `orch_dispatch` takes the package id for every implementation and review dispatch; for a review for HIGH-risk work it refuses a reviewer route of the same model family as the implementation route, and it records the tree for `orch_check_review` (Review). Before a review is dispatched, `orch_check_handoff` must say ready (with `reReview` in a correction cycle). It checks the marker, the head commit named in the report, a clean worktree, an idle or gone executor, a claim per contract row, the spec coverage (below), that no test was weakened (Fix), that each `regression_test` fails on the base and passes on the branch, that only owned paths changed, and that no secret was added. Two things stay with the Orchestrator: the report raises no open contract doubt, and no revision cycle is running in that worktree.

**Package file.** Before dispatch, the Orchestrator creates `.planning/ledger/<ID>.package.yaml` once with `ledger_update`: `id`, `objective`, `risk`, `base`, `branch`, optional `worktree`, `owned_paths`, optional `protected_paths`, `contract` rows (`id`, `claim`, `evidence`), `checks` (the battery), `report`, and optional `executor`, `route` and `skills` (which may only narrow the executor card's skill list). A contract row for a bug fix may carry `regression_test`, a command that must fail on the old code and pass on the new. Paths where tests may legitimately change are listed in `tests_may_change`. It also names the spec sections the package implements, in `specs` (`.planning/specs/<file>.md#<heading>`), or says why there are none, in `specs_none`; a package file without one of them is refused. The handoff check and the merge read it. A change of contract is a new package id, not an edit.

**Spec coverage.** Every executor report has a `Spec coverage` section. For each section named in `specs` it lists the requirements the change touches and the evidence for each (test, command, `path:line`). The handoff check refuses a report whose section does not name every cited spec section, or a cited section that does not exist. The contract rows come from those sections; a requirement in a cited section that no row covers is a brief defect, found by the reviewer on the medium- and high-risk routes (step 6).

## Start

### High-risk plan check

On the high-risk route nothing is implemented until the plan has been checked. First, code: `orch_dispatch` refuses the implementation dispatch when an owned path's directory, a protected path, a check command or a `regression_test` command does not exist. Then a fresh reviewer reads the plan back: dispatch the reviewer role with the package id and `readback`. It writes, in about ten lines, what will be built and what done looks like, lists each mismatch with the code, and ends with `READBACK_COMPLETE: <ID> RESULT=<MATCH|MISMATCH>`. The Orchestrator compares that with the package objective. When both agree and the result is MATCH, it appends a `## Plan checked` ledger section with `result: match` and the read-back path; the implementation dispatch is refused until the last such section says so. A mismatch or a failed check goes back to whoever wrote the package, and a corrected contract is a new package (Briefs, Defective packages). Fix cycles skip the plan check.

### Worktree-isolated execution

Migration-style streams that must not disturb a live or in-flight workstream run one Git worktree per acceptance package, under a stated path, branched from a human-authorized checkpoint commit, with scope limited to listed paths. The Orchestrator authorizes and dispatches this worktree-per-package execution within the human-authorized Git boundary; the assigned worker performs the Git mutations. Worktrees are separate checkouts and never touch live systems or in-flight runs. The Orchestrator never creates, disposes, or switches worktrees, and never performs Git mutations by hand. Merge-back is the package's **closing step**, never an independent assignment: it runs through `orch_merge_back` after the package is `ACCEPTED`, in the recorded order (main document, Guardrails). Worktree creation and merge-back are Git actions: separate explicit authorization, per the main document — which step 11's `auto` mode may supply **in advance** for a stated scope.

### Self-containment acceptance (promotion streams)

When a package promotes code into a new root, acceptance additionally requires: a clean scan showing zero outward references to the old location, including in comments; every import resolving entirely inside the new root; and the full test battery green from a clean checkout of the new root alone.

### Research boundary

Findings that require repository code or live/cluster/network action become execution packages; research never edits code and never substitutes for a package. A research brief attached as context to a plan does not settle scope and never lowers the acceptance bar.

## Review

**Step 5. Dispatch one fresh Independent Reviewer**, for the package (independence: main document), using the reviewer route current at dispatch time, not an assumed permanent model. Dispatch it with the package id; when it completes, `orch_check_review` must say the tree is unchanged before the verdict counts.

**Steps 6 and 7. Reviewer authority and the simplicity bar.** What a reviewer may block on, the simplicity and maintainability bar, the evidence rules, the finding classes and the review file are worker text in `fragments/review.md`, with the RC1–RC12 criteria for risk tier HIGH in `fragments/review-full.md`. On the medium-risk route the reviewer follows `fragments/review-checked.md` instead: findings only, each with a reproduction, or OK. The Orchestrator judges a review against them, from the review file alone. "Step-7 findings" in this skill and the others mean findings that meet the simplicity bar there: concrete code evidence, a tangible cost, and a materially simpler alternative.

**Step 8. Insufficient verdicts.** A reviewer that cannot reach a reliable verdict reports `REVIEW_INSUFFICIENT` and stops. The Orchestrator may then make one replacement assignment only if it stays within an existing route. Any change of route, provider, or model family is a routing change for the human. `REVIEW_INSUFFICIENT` is never a refusal on routing, model, provider, or family grounds. A rejected brief returns with the Executor's `BRIEF_REJECTED` and follows Briefs, Defective packages, not a correction cycle. Spec doubt goes to the Planner spec-doubt session; a genuinely new decision goes to the Question Pool. A rejected brief is never a `HANDOFF_FAILED`, never silently substituted.

## Fix

**Step 9. Corrections (bounded revision loop).** A FAIL caused by a correctable same-scope mistake with no design or scope change enters a bounded revision loop the Orchestrator runs **without human involvement**:

- **Evidence gate, not an assurance.** Before any cycle the Orchestrator records a reproduction of each blocking finding: the exact command and its output, the failing test, a hash or diff, or the concrete `path:line` relationship. A finding with no recorded reproduction is not actionable and triggers no revision. The gate leaves an artifact, not a claim — this is the primary control against acting on a false positive.
- **Only objective findings may start a cycle:** a failing test, a violated invariant, a scope or authorization violation, a missing required evidence item, or a step-7 complexity finding that already meets the evidence bar. Taste, style preference, and "I would have written it differently" are recorded as NON-BLOCKING and never trigger a cycle.
- **Deterministic evidence first.** Machine-checkable proof (test result, hash, diff, scope check) is required wherever it exists. LLM judgment is used only for genuinely subjective calls, which default to non-blocking.
- One cycle = one fresh implementation assignment fixing only the recorded blocking findings, dispatched with the package id and the findings path (Briefs, Corrections), followed by a re-run of each recorded reproduction. A fresh independent review per Review above follows only when the risk is HIGH or a finding could not be reproduced mechanically; otherwise the passing reproductions plus the repository checks are the final check.
- **No test weakening.** A revision may never delete, skip, or relax a test, assertion, or invariant to make a failure disappear. The handoff check refuses deleted tests, new skip or focus markers, and lost assertions outside `tests_may_change`; a test change it lets through is still a review concern.
- The loop is capped at **three revision cycles per package**: each cycle is a `## Fix cycle <n>` ledger section, and `ledger_update` refuses a fourth. The cap is a safety bound, not a target.
- A revision addresses only the recorded blocking findings and their direct consequences; it never widens scope. NON-BLOCKING findings are recorded, not fixed in the loop.
- Reviewer and coder never talk directly or form a standing pair. Reviewer authority is Review, step 6 above; every cycle is a normal Orchestrator dispatch and is audited like any other.
- **Escalate to the human, and loop no further**, when: the cap is reached; the same blocking finding survives a cycle (no progress); coder and reviewer disagree on a finding; the fix needs a design or scope change; newly exposed ambiguity appears; or the next step is irreversible (merge, ledger, live action).
- **Record the stop reason** for every loop exit as a `## Loop stopped` section with `reason: completed | max_cycles | no_progress | disagreement | scope_change | escalated`. `ledger_update` refuses the next state section after a fix loop until it exists, so a stall is visible rather than averaged away.

Repeated failure, a design/scope change, or newly exposed ambiguity escalates to the Orchestrator and, when needed, planner rework or the human.

## Finish

**Step 10. Acceptance.** A PASS verdict accepted by the Orchestrator means the package has **met its acceptance bar**; it does not by itself put the package's code into the shipping tree (step 11 does that). Dependent work unlocks only once its prerequisites are accepted **and, where a prerequisite ran in a worktree, integrated** — so a dependent worktree is always branched from a checkpoint that already contains what it depends on.

**Step 11. Merge-back — the package's completing step, not a package of its own.** A package that ran in a worktree branch reaches the shipping tree only here, and only **after** step 10 accepts it: a PASS verdict comes first, and a FAILed or rejected package is never merged. The merge-back is therefore:

- **the closing step of an already-planned package**, not a new acceptance package. It is never partitioned by the Planner as its own package, never carries its own acceptance bar, and is **not board work in the feature sense** — it is tracked as the package's closing state in the ledger, not opened as a separate task. Its method is settled by the package's own contract (branch, base, owned paths) plus live Git evidence at execution time; it needs no new plan.
- **authorized in one of two modes, chosen by the human and recorded with the package in the ledger:**
  - **`auto`** — the human pre-authorizes the merge, for one package or a standing batch, so the step **fires as soon as the package is `ACCEPTED`**, with no further ask. Pre-authorization is real Git authorization: it must be explicit, recorded with its exact scope, and it never covers a package outside that scope.
  - **`pending`** — the human authorizes **each** merge explicitly after reviewing the acceptance.
     **Absent a recorded pre-authorization the mode is `pending`.** The default is fail-closed: an unrecorded, stale, or ambiguous authorization is never treated as `auto`.
- **still a Git action under the main document's Git boundary**, and it remains **separate explicit authorization** unless mode `auto` has already supplied it. The Orchestrator records the authorization as a `## Merge authorized` ledger section holding `scope: <branch> -> <base>`, then runs `orch_merge_back`, which refuses without that section or before `ACCEPTED`. There is no merge worker.
- **delivered as a pull request a human learns from.** Where a package ships as a PR, its title and body are written with `write-pr` (named by id; never assumed auto-discovered). The body carries the reasoning the diff cannot show — why this way, what was rejected, how a reviewer checks it — in plain words with every term of art defined where it first appears. Nothing in the title, body, commit message, or trailers states or implies what tool or model produced the change: a PR is read as the work of the people accountable for it.
- **verified by `orch_merge_back`**: the owned paths are confirmed as the branch's delta, the checks run before and after, a check that passed before and fails after aborts the merge, and a conflict aborts it and goes back to the package's executor, never resolved by discarding a side.
- **expected to be a no-op for the acceptance bar.** A successful merge proves the tree still builds; it never substitutes for the package's review, and a green post-merge run cannot rescue a FAILed review.

## States and task ledger

Execution states: `PLANNING` (when Planner work is needed; see `house-rules`, Classify and route, and Briefs above), `READY`, `AUTHORIZED`, `IMPLEMENTING`, `READY_FOR_REVIEW`, `REVIEWING`, `ACCEPTED`, `AWAITING_INTEGRATION` (accepted, worktree branch not yet merged — the resting state of a `pending` merge), `INTEGRATED` (step 11 done), `BLOCKED`, `ESCALATED`. Low-risk work never enters `READY_FOR_REVIEW` or `REVIEWING` (see the top of this skill). `ACCEPTED` alone is not a finished package: a worktree package is finished only at `INTEGRATED`. The Orchestrator keeps a lean task ledger in `.planning/ledger` — package, state, date, report link — recording every package state transition through to `INTEGRATED` as a section headed by the state name (`## ACCEPTED`) (a worktree package is finished there, not at `ACCEPTED`). Only the Orchestrator writes it; all other roles read. It sits alongside the decision log and the spec artifact (`.planning/decisions`, `.planning/specs`) and never amends them. Decision-item transitions are recorded in the same ledger by item ID (decision doc, States).

## Markers

The markers each role emits are below.

### Executor and Reviewer

Their markers and final-message rules are worker text, in `fragments/implementation.md`, `fragments/review.md` and `fragments/readback.md`:

```text
IMPLEMENTATION_READY_FOR_REVIEW: <ID> REPORT=<path>
IMPLEMENTATION_BLOCKED: <ID> REASON=<reason> REPORT=<path>
BRIEF_REJECTED: <ID> REASON=<reason> REPORT=<path>
REVIEW_COMPLETE: <ID> RESULT=<PASS|FAIL> REPORT=<path>
REVIEW_INSUFFICIENT: <ID> REQUIRED_CAPABILITY=<capability> REASON=<reason> REPORT=<path>
READBACK_COMPLETE: <ID> RESULT=<MATCH|MISMATCH> REPORT=<path>
```

### Planner (planning)

```text
TASK_CONTRACT_READY: <ID> ARTIFACT=<path>
```

The marker line is the first line of the Planner's final message, followed by a short summary pointing to the artifact; the Orchestrator receives that message when the turn ends. If the Planner is blocked or has a question, it ends the turn with a final message that says so; it never stops silently.

## Refactor variant

Standalone, non-feature refactors — large one-time structural changes not triggered by a feature — follow this variant. It is for a large, one-time structural refactor that is **not** triggered by a feature package. Feature-driven
refactoring stays in the sections above and rides the same lifecycle as the
feature it serves. This variant reuses the same roles, routes, review contract, ledger, and correction
loop as ordinary execution; only the trigger and the acceptance evidence differ.
Control-plane invariants live in the `house-rules` skill (`.planning/orch/skills/house-rules/SKILL.md`).

### When this variant applies

- The human asks for a structural change to existing code with no new behavior.
- A diagnosis (`review-structure` in discover or boundaries mode, or a structural finding) proposes
  a refactor, and the human accepts it as worth doing on its own.
- A technical-debt backlog item is the entry point for a standalone refactor: diagnosis at Step 1 turns
  the accepted item into a scoped refactor plan and execution package. A backlog entry or selection is not
  edit authorization; the human must still authorize scope at Step 3. The Orchestrator tracks item state in
  `.planning/ledger`; the Architect's proposed content register remains subject to the
  Orchestrator's ruling.

It does **not** apply to a refactor that is part of delivering a feature (in-scope work in that feature's
package) or to a direction that is still open (route to decision work first). No new role or route
is introduced.

### Difference from feature packages

- There is no feature spec and no new behavior to build.
- The acceptance criterion is **behavior unchanged plus measurable simplification**. The burden of proof is
  behavior preservation: existing tests, captured golden/differential evidence, and the invariants named in
  diagnosis.
- Because the whole point is to change structure without changing behavior, a slipped behavior change is
  the primary failure mode and scope creep (unrelated cleanup) is the secondary one.

### Steps

1. **Diagnose and scope.** `review-structure` in discover mode names the target, symptom, root cause,
   blast radius, invariants, risk, the not-to-change list, and the smallest boundary; its boundaries mode
   applies when the change crosses packages, layers, or ownership. The result is a refactor plan report (a working
   artifact, never canonical).
2. **Gate.** The complexity gate in `code-factory` (`references/anti-overengineering.md`) reviews the plan and may REJECT it. Reject speculative, architecture-
   cosplay, or non-measurable refactors; a refactor that cannot state a measurable simplification does not
   proceed.
3. **Authorize.** The human authorizes the refactor scope (owned paths) before any edit. Its risk is
   classified like any other work (`house-rules`, Risk): size alone does not make it HIGH. Initiation is a human call.
4. **Capture the baseline.** Record the baseline commit and a byte-identical `git status`, the full validation
   battery and its current result, and golden output for any behavior not covered by tests. This is the
   reference the whole refactor is measured against. (`refactor-code` pre-flight requires the same; where running tests is authorized, `measure-code` records
   the baseline numbers.)
5. **Split into coherent slices.** Break the plan into small, independently reviewable, behavior-preserving
   slices that each leave the tree green. Per slice, `refactor-code` runs small change → format/lint →
   compile/type-check → targeted tests.
6. **Check behavior preservation once, at the end.** Each slice is proved by step 7's battery as it
   lands. One fresh Independent Reviewer then checks the whole refactor, or each slice when the risk is
   HIGH, and verifies: the named invariants hold; no behavior change slipped in; the claimed simplification actually happened (structure
   changed, not merely moved); no unrelated cleanup or scope creep; and no unjustified new abstraction,
   indirection, or configuration. This variant specifies the behavior-preservation checks.
7. **Full battery at slice end.** Each accepted slice leaves the full validation battery green from a clean
   checkout, and the final slice reproduces the captured baseline behavior (differential or golden evidence)
   — not merely passing targeted tests. A green run must never be obtained by weakening, skipping, deleting,
   or relaxing a test: behavior preservation is proved against the captured baseline, not an edited test.
8. **Acceptance and merge.** The final review's PASS completes the refactor (each slice's PASS, when the risk is HIGH). Merge-back is an authorized Git action run with `orch_merge_back`,
   exactly as for worktree execution.

### Failure and rollback

A slice that breaks behavior is reverted to the last known-green baseline, not patched further forward;
revert is an authorized Git action. A correctable same-scope mistake follows the bounded revision loop in
Fix (step 9) above. A design or scope change, a repeated failure, or newly exposed ambiguity
escalates like any other execution work.

### Markers and ledger

Reuse the execution markers. Add `REFACTOR_BASELINE_CAPTURED: <ID> COMMIT=<sha> REPORT=<path>` after step 4.
Package states, the ledger, and the one-writer rules are unchanged from the sections above.
