---
name: deliver-task
description: Delivery of settled work - planning briefs, executor start, independent review, the bounded fix loop, acceptance and merge-back, ledger states, and refactor packages for standalone behaviour-preserving refactors. Use for any settled task.
metadata:
  scope: harness
---

# Deliver Task

Settled work only. Unsettled questions go to decision work first.
Control-plane invariants (authorization, risk; routing stays with the Orchestrator) live in the `house-rules` skill (`.planning/orch/skills/house-rules/SKILL.md`).
This skill defines the Architect's work with the Planner and execution packages.
A standalone refactor is an ordinary package with a `refactor` block (`routes/refactor.md`).

This lifecycle is the high-risk route (`house-rules`, Classify and route, Delivery route); the medium-risk route uses parts of it. `orch_run` takes a package through its route and records the route in the ledger with the `IMPLEMENTING` section. Low-risk work skips review: a worker or the Orchestrator itself does the task (Finish), and it goes from `IMPLEMENTING` straight to `ACCEPTED` once the tests and repository checks named in its report have passed and the handoff check says ready, which includes the report's Spec coverage section (Briefs). The ledger links that report as the evidence. CRAP and duplication deltas are recorded on every route and never gate or move a package. Medium-risk work gets one checked review (`routes/review-and-fix.md`) and at most one fix cycle; it never enters the RC criteria or a second cycle.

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

Workers do not read this skill. `orch_run` builds each implementation and review brief from the package file and the worker text in `fragments/`: the package fields first, with the human's own messages above the contract, then `fragments/implementation.md` (with `fragments/implementation-fix.md` in a fix cycle) or, for a review, `fragments/review-cases.md` and by delivery route `fragments/review-checked.md` (medium risk) or `fragments/review.md` (high risk, with `fragments/review-full.md` for risk tier HIGH). A low-risk package gets no review brief: the build refuses one. Nobody hand-writes a task or review brief, and the build refuses a package with a missing or invalid field. This covers execution-lane briefs only; the Planner brief keeps its template (`templates/plan-brief.md`), and decision-side briefs are unchanged.

**Authorship.** When the trigger in `house-rules`, Classify and route holds, the Planner authors the package files, one per package, with the plan report. Otherwise the Orchestrator opens the package itself with `orch_open`, and may still call a Planner when the contract is hard to get right. Short duration or small effort never overrides the trigger.

**Gate.** Code checks a package file's fields and spec references when it is created and again when a brief is built. The Orchestrator still reads a Planner-authored package's objective and contract rows against the settled spec and passes it or rejects it back with a reason; it never rewrites it. For its own package, the same reading is a self-check before dispatch, not acceptance of the work.

**Defective packages.** A package file is written once, so a deficient one is never patched in place. When only a field was wrong, such as a file missing from `owned_paths`, call `orch_open` with `replaces: <ID>` and the fields that change: the rest is copied, the work done so far goes along, and the old package is closed. When the work itself turns out not to be clear and bounded, a Planner writes the new package, and the Orchestrator records in the ledger that skipping the Planner was wrong. An Executor's `brief_rejected` result, a Reviewer finding traced to the contract, or the Orchestrator's own discovery can each start this path. Unresolved design returns to the decision workflow, and a contract defect never enters a correction cycle.

**Corrections.** After a FAIL, the next `orch_run` starts the fix cycle for the same package: it takes the cycle number from the ledger and the findings from the failed review, and the built brief adds `fragments/implementation-fix.md` with the findings path, and nothing else. The re-review is built the same way and adds `fragments/review-recheck.md`. Human authorization boundaries, independent review and, for HIGH-risk work, family separation at dispatch are unchanged.

**Never in a package file:** routing, model, provider or family content; hand-typed commit hashes (the reviewer captures the commit itself, and a mismatch with the report is baseline drift); verdict language or expected findings; refusal authority on routing grounds; anything that overrides executor worktree isolation or reviewer read-only.

Briefs stay concise: commands may be chosen within the authorized scope and recorded in the report; architecture is settled by the human-facing workflow. Before dispatch, the Orchestrator verifies baseline, scope, authorization, risk route and acceptance criteria. `orch_run` takes only the package id. For a review of HIGH-risk work it refuses a reviewer route of the same model family as the implementation route, and it records the tree to prove later that the reviewer changed nothing (Review). Before a review starts, the handoff check must say ready; `orch_run` runs it, and sends a failed one back to the executor, twice at most. It checks the `orch_report` ready result, the reported head commit against the branch head, a clean worktree, an idle or gone executor, a claim per contract row, the spec coverage (below), that no test was weakened (Fix), that each `regression_test` fails on the base and passes on the branch, for a refactor package that behaviour and metric hold against the base (Refactor packages), that only owned paths changed, and that no secret was added. Two things stay with the Orchestrator: the report raises no open contract doubt, and no revision cycle is running in that worktree.

**Package file.** `orch_open` writes `.planning/ledger/<ID>.package.yaml` and the `READY` section. The Orchestrator gives the judgments: `objective`, `risk_answers` (`house-rules`, Risk), `owned_paths`, `contract` rows (`claim`, `evidence`), and the spec sections the package implements in `specs` (`.planning/specs/<file>.md#<heading>`), or why there are none in `specs_none`. When needed it adds:

- `checks`: commands that must pass besides the repository's own, which code picks by the owned paths.
- `regression_test` on a contract row for a bug fix: a command that must fail on the old code and pass on the new.
- `tests_may_change`: existing test files that may lose or change assertions.
- `refactor`: for a standalone refactor (Refactor packages).
- `route`, `protected_paths`, `plan`, and `skills` (which may only narrow the executor card's skill list).

Code also saves the human's messages word for word beside the package file, and the worker and the reviewer see them above the contract. Where the two differ, the human's words win and the worker reports the difference, so read that part of its report. Code fills in the rest: id, base, branch, report path, claim ids, dates and commits. It tries the commands on the base first and refuses one that can never work. A Planner writes its package files directly and also gives `id`, `base` (the local branch to merge into, such as `main`; never a commit), `branch`, `report`, the claim ids, and `risk`, the tier its `risk_answers` give.

**Spec coverage.** Every executor report has a `Spec coverage` section. For each section named in `specs` it lists the requirements the change touches and the evidence for each (test, command, `path:line`). The handoff check refuses a report whose section does not name every cited spec section, or a cited section that does not exist. The contract rows come from those sections; a requirement in a cited section that no row covers is a brief defect, found by the reviewer on the medium- and high-risk routes (step 6).

## Start

The route decides what else you read. **Medium or high risk:** `routes/review-and-fix.md` (review and the fix loop). **High risk:** also `routes/high-risk.md` (plan check, worktree-isolated execution, self-containment acceptance, research boundary). **Drift check:** `routes/drift.md`. **A package with a `refactor` block:** `routes/refactor.md`. Low-risk work needs none of them. Paths are relative to this skill's folder, `.planning/orch/skills/deliver-task/`.

## Finish

**One call.** Call `orch_run` with the package id once the package is open, and again each time one of its workers reports. It reads the package's record and does whatever is open, in order: the read-back (high risk), the executor, the handoff check, the review and its verdict (medium and high risk), a fix cycle after a FAIL, the `ACCEPTED` section, the merge, and the `INTEGRATED` section. It stops when a worker is busy or a decision is needed, and says what to do next; calling it again repeats nothing that is done. Do not start those workers, run those checks or write those sections by hand. Calling it accepts what the worker handed over, so read the report, the read-back or the review first, and call it only when that satisfies you. To answer a worker's question, or to tell a stopped worker how to go on, pass `message`.

**Doing low-risk work yourself.** Call `orch_run` with `self: true`. It prepares the same folder and branch a worker would get and names the folder: edit and test there, and leave Git alone. Then call `orch_run` with `shown`: for each contract id and spec reference, how it was shown, and `doubt` for anything you are not sure of. It commits, writes the report, runs the handoff check and the package's checks, and goes on to acceptance and merge. When something fails, fix it in the folder and call it with `shown` again. `self: false` hands the work to a worker instead.

**Step 10. Acceptance.** A PASS verdict accepted by the Orchestrator means the package has **met its acceptance bar**; it does not by itself put the package's code into the shipping tree (step 11 does that). Dependent work unlocks only once its prerequisites are accepted **and, where a prerequisite ran in a worktree, integrated** — so a dependent worktree is always branched from a checkpoint that already contains what it depends on.

**Step 11. Merge-back — the package's completing step, not a package of its own.** A package that ran in a worktree branch reaches the shipping tree only here, and only **after** step 10 accepts it: a PASS verdict comes first, and a FAILed or rejected package is never merged. The merge-back is therefore:

- **the closing step of an already-planned package**, not a new acceptance package. It is never partitioned by the Planner as its own package, never carries its own acceptance bar, and is **not board work in the feature sense** — it is tracked as the package's closing state in the ledger, not opened as a separate task. Its method is settled by the package's own contract (branch, base, owned paths) plus live Git evidence at execution time; it needs no new plan.
- **authorized in one of two modes, chosen by the human and recorded with the package in the ledger:**
  - **`auto`** — the human pre-authorizes the merge, for one package or a standing batch, so the step **fires as soon as the package is `ACCEPTED`**, with no further ask. Pre-authorization is real Git authorization: it must be explicit, recorded with its exact scope, and it never covers a package outside that scope.
  - **`pending`** — the human authorizes **each** merge explicitly after reviewing the acceptance.
     **Absent a recorded pre-authorization the mode is `pending`.** The default is fail-closed: an unrecorded, stale, or ambiguous authorization is never treated as `auto`.
- **still a Git action under the main document's Git boundary**, and it remains **separate explicit authorization** unless mode `auto` has already supplied it. The Orchestrator passes the human's own words as `mergeApproval` to `orch_run`, which records them in a `## Merge authorized` ledger section with `scope: <branch> -> <base>`; a pre-authorization already recorded there also counts. Without either, the package rests at `AWAITING_INTEGRATION`. The merge also needs the checks' own pass at the branch head: the handoff check said ready and, on medium and high risk work, a PASS verdict was recorded. Prose in the ledger cannot stand in for these records, and a later commit makes them stale. There is no merge worker.
- **delivered as a pull request a human learns from.** Where a package ships as a PR, its title and body are written with `write-pr` (named by id; never assumed auto-discovered). The body carries the reasoning the diff cannot show — why this way, what was rejected, how a reviewer checks it — in plain words with every term of art defined where it first appears. Nothing in the title, body, commit message, or trailers states or implies what tool or model produced the change: a PR is read as the work of the people accountable for it.
- **verified by `orch_run`**: the owned paths are confirmed as the branch's delta, the checks run before and after, a check that passed before and fails after aborts the merge, and a conflict aborts it and goes back to whoever did the work, never resolved by discarding a side.
- **expected to be a no-op for the acceptance bar.** A successful merge proves the tree still builds; it never substitutes for the package's review, and a green post-merge run cannot rescue a FAILed review.

## States and task ledger

Execution states: `PLANNING` (when Planner work is needed; see `house-rules`, Classify and route, and Briefs above), `READY`, `AUTHORIZED`, `IMPLEMENTING`, `READY_FOR_REVIEW`, `REVIEWING`, `ACCEPTED`, `AWAITING_INTEGRATION` (accepted, worktree branch not yet merged — the resting state of a `pending` merge), `INTEGRATED` (step 11 done), `BLOCKED`, `ESCALATED`. Low-risk work never enters `READY_FOR_REVIEW` or `REVIEWING` (see the top of this skill). `ACCEPTED` alone is not a finished package: a worktree package is finished only at `INTEGRATED`. The Orchestrator keeps a lean task ledger in `.planning/ledger` — package, state, date, report link — recording every package state transition through to `INTEGRATED` as a section headed by the state name (`## ACCEPTED`) (a worktree package is finished there, not at `ACCEPTED`). Only the Orchestrator writes it; all other roles read. It sits alongside the decision log and the spec artifact (`.planning/decisions`, `.planning/specs`) and never amends them. Decision-item transitions are recorded in the same ledger by item ID (decision doc, States).

## Worker outcomes

A worker that stops is done, and code checks what that means: an implementation is `ready` when its report is written and its work committed, a plan or decision is `done` when its report is written. What code cannot know, the worker reports with `orch_report`: a verdict, a block, a question. Both end in `<report>.result.json` beside the report; there are no text marker lines to type. A `question` (in `reason`) keeps the worker open until the Orchestrator answers with `orch_run` `message`.

| Kind | Roles | By stopping | With `orch_report` |
| --- | --- | --- | --- |
| `implementation` | Executor (`fragments/implementation.md`) | `ready` | `blocked`, `brief_rejected`, `question` |
| `review` | Reviewer (`fragments/review-cases.md`, then `review-checked.md` or `review.md`) | – | `pass`, `fail` (with `cases`), `insufficient`, `question` |
| `readback` | Reviewer (`fragments/readback.md`) | – | `match`, `mismatch`, `insufficient`, `question` |
| `other` | Planner, Researcher (`check-drift`) | `done` | `blocked`, `question` |

If something is missing when a worker stops, its session tells it once what, and it goes on. If it stops again, the session records `no_report` with what is missing; a review without a verdict ends here and never counts as a pass. The relay emits `turn_ended` so the Orchestrator can inspect and follow up.
