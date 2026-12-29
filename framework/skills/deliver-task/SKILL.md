---
name: deliver-task
description: Delivery of settled work - planning briefs, executor start, independent review, the one fix, acceptance and merge-back, ledger states, and refactor packages for standalone behaviour-preserving refactors. Use for any settled task.
metadata:
  scope: harness
---

# Deliver Task

Settled work only. Unsettled questions go to decision work first.
Control-plane invariants (authorization, risk; routing stays with the Orchestrator) live in the `house-rules` skill (`.planning/orch/skills/house-rules/SKILL.md`).
This skill defines the Architect's work with the Planner and execution packages.
A standalone refactor is an ordinary package with a `refactor` block (`routes/refactor.md`).

`orch_run` takes a package through the route its risk gives it (`house-rules`, Classify and route, Delivery route) and records that route in the ledger:

- **Low risk:** a worker or the Orchestrator does the task (Finish), straight from the human's words. No plan, no contract rows and no review. The report, linked in the ledger, is the evidence.
- **Medium risk:** the same, plus one review that tries to break the change and at most one fix cycle (`routes/review-and-fix.md`).
- **High risk:** the whole lifecycle below; code checks the plan's paths and commands first, and a goldfish reads the plan once (`routes/high-risk.md`).

## Plan

The Planner is required under `house-rules`, Classify and route. Authorship and defective-package rework follow Briefs below. The Orchestrator supplies intent and evidence pointers.

The planner partitions the settled specification (`.planning/specs`, produced by the decision workflow) into acceptance packages (Package sizing): each the smallest slice that is independently useful, testable and reviewable, small enough for the assigned executor to deliver and big enough to be worth a review. Executor capability limits the size of a package only, never its acceptance criteria, risk tier or evidence; where size and risk conflict, risk and the settled spec win. The planner records the breakdown in a plan report (a working artifact, never canonical), never lowers the acceptance bar the spec sets, and never redesigns.

**Spec-doubt sessions.** When the planner sees drift or ambiguity in the spec, it says so instead of improvising, and the Orchestrator convenes one round per issue between planner and architect, without judging the content. The result is a clarification, folded into the plan report before any dispatch with specs, decision log and ledger unchanged, or a genuinely new decision, which goes to the Question Pool for normal triage.

### Package sizing

**Step 1. Size the package.** Review occurs once per coherent acceptance package, not once per executor checkpoint. A package ends at the smallest independently useful exercised behavior boundary — not an internal helper, file, or checkpoint — and may contain related executor checkpoints under one objective, authorization, risk, and ownership. There is no fixed file or task minimum; the package takes its highest actual consequence/risk.

**Step 2. Include the first consumer.** When a helper, abstraction, schema, or foundation has a known first consumer, include that first integration in the same package whenever objective, authorization, ownership, dependencies, and reviewability permit; if the next package would mostly repeat the same behavioral tests or assumptions, merge them. The step-1 "smallest independently useful" boundary governs any merge-or-split call.

**Step 3. Split when required.** Split for an unresolved decision, different authorization or ownership, live action, separate security boundary, substantially different objective, or loss of executor/reviewer comprehensibility.

**Step 4. Keep the package provisional.** The executor keeps focused tests and boundaries green at checkpoints, but the package remains provisional until review. Review immediately before handoff to another owner, package, or downstream consumer — never between a foundation and its first integration inside one package (step 2) — or when a shared interface, HIGH risk, live/deployment/security/privacy/identity/authorization, concurrency/retry/cancellation/recovery, scope, or design boundary is crossed.

## Briefs

Workers do not read this skill. `orch_run` builds each implementation and review brief from the package file, the human's own messages and the worker text in `fragments/`. Nobody hand-writes one. The Planner brief has its own template (`templates/plan-brief.md`), and decision-side briefs are written by hand.

**Authorship.** When the trigger in `house-rules`, Classify and route holds, the Planner authors the package files, one per package, with the plan report. Otherwise the Orchestrator opens the package itself with `orch_open`, without contract rows when the risk is low, and may still call a Planner when the contract is hard to get right. Short duration or small effort never overrides the trigger.

**Gate.** Code checks a package file's fields and spec references when it is created and again when a brief is built. The Orchestrator still reads a Planner-authored package's objective and contract rows against the settled spec and passes it or rejects it back with a reason; it never rewrites it. For its own package, the same reading is a self-check before dispatch, not acceptance of the work.

**Defective packages.** A package file is written once, so a deficient one is never patched in place. When only a field was wrong, such as a file missing from `owned_paths`, call `orch_open` with `replaces: <ID>` and the fields that change: the rest is copied, the work done so far, the route it had reached and the test cases that failed its reviews go along, and the old package is closed. A case is dropped when the correction no longer holds the words it quotes. When the human has changed their mind about such words, open a package without `replaces` instead, because their earlier messages go along too. When the work itself turns out not to be clear and bounded, a Planner writes the new package, and the Orchestrator records in the ledger that skipping the Planner was wrong. An Executor's `brief_rejected` result, a Reviewer finding traced to the contract, or the Orchestrator's own discovery can each start this path. Unresolved design returns to the decision workflow, and a contract defect never enters a correction cycle.

**Corrections.** After a FAIL, the next `orch_run` starts the fix cycle for the same package, with the findings of the failed review, and then a recheck of that fix alone. When the recheck fails too, the human decides.

**Never in a package file:** routing, model, provider or family content; hand-typed commit hashes (the reviewer captures the commit itself, and a mismatch with the report is baseline drift); verdict language or expected findings; refusal authority on routing grounds; anything that overrides executor worktree isolation or reviewer read-only.

**Before dispatch** the Orchestrator verifies baseline, scope, authorization, risk and acceptance criteria. **Before a review or acceptance** `orch_run` runs the handoff check on the executor's work: report and commit, contract and spec coverage, owned paths, secrets, weakened tests, `regression_test`s, and for a refactor its metric. A failed check goes back to the executor, twice at most. Two things stay with the Orchestrator: the report raises no open contract doubt, and no revision cycle is running in that worktree.

**Package file.** `orch_open` writes `.planning/ledger/<ID>.package.yaml` and the `READY` section. The Orchestrator gives the judgments: `objective`, `risk_answers` (`house-rules`, Risk), `owned_paths`, `contract` rows (`claim`, `evidence`) for the choices the request leaves open, and the spec sections the package implements in `specs` (`.planning/specs/<file>.md#<heading>`), or why there are none in `specs_none`. When needed it adds:

- `shape`: in a few lines, which functions or types to add or change, and in which file. No code.
- `on_failure`: one line, when the change calls something outside the program (a service, another command, the disk) or does several steps that belong together. Say what is kept, what is undone and what the user sees when a call fails or the run stops halfway. Leave it out when neither applies.
- `checks`: commands that must pass besides the repository's own, which code picks by the owned paths.
- `regression_test` on a contract row for a bug fix: a command that must fail on the old code and pass on the new; inline python or node code that passes on base is refused.
- `tests_may_change`: existing test files that may lose or change assertions.
- `refactor`: for a standalone refactor (Refactor packages).
- `route`, `protected_paths`, `plan`, and `skills` (which may only narrow the executor card's skill list).

**The plan stays short.** Code saves the human's messages word for word beside the package file, and the worker and the reviewer see them above the contract. So the plan never repeats or rewords them. It holds three things: the files (`owned_paths`), the shape of the code, and the choices the request left open. Read the code you will change before you write it. A contract row settles one open case that changes the code: what was chosen and why, and what will show it. `contract: []` says that nothing is open.

**A doubt that would change the code is tried, not guessed.** Run a short throwaway script in a new temporary folder, on a copy of the code, and never against a real service or real data. Write what it showed in the row's `evidence`. A doubt that would leave the code the same needs no script and no row.

Where the plan and the human's words differ, the words win and the worker reports the difference, so read that part of its report. Code fills in the rest: id, base, branch, report path, claim ids, dates and commits. It tries the commands on the base first and refuses one that can never work. A Planner writes its package files directly and also gives `id`, `base` (the local branch to merge into, such as `main`; never a commit), `branch`, `report`, the claim ids, and `risk`, the tier its `risk_answers` give.

**Spec coverage.** Every executor report has a `Spec coverage` section. For each section named in `specs` it lists the requirements the change touches and the evidence for each (test, command, `path:line`). The handoff check refuses a report whose section does not name every cited spec section, or a cited section that does not exist. The sections speak for themselves, so a contract row only settles what they leave open. Code that misses a requirement in a cited section is a finding, also when no row covers it (step 6).

**Rules that must keep holding.** `docs/SPEC.md` holds the few rules that every change has to respect, whatever it is about; `.planning/specs` says what to build. Each rule is a heading such as `## R3: Merges need a review` with one sentence that can be proved false. When the file is there, code copies its rules into every implementation and review brief, and the reviewer on the medium- and high-risk routes checks them in the diff and in the unchanged code it calls. A broken rule comes back with its id and the `path:line` that breaks it. Low-risk work has no reviewer, so nobody checks the rules there. When the human asks for a change that alters a rule, add `docs/SPEC.md` to `owned_paths` and a contract row with the new sentence, so that rule and code change together. Never change a rule to make a review pass.

## Start

The route decides what else you read. **Medium or high risk:** `routes/review-and-fix.md` (review and the one fix). **High risk:** also `routes/high-risk.md` (plan check, worktree-isolated execution, self-containment acceptance, research boundary). **Drift check:** `routes/drift.md`. **A package with a `refactor` block:** `routes/refactor.md`. Low-risk work needs none of them. Paths are relative to this skill's folder, `.planning/orch/skills/deliver-task/`.

## Finish

**One call.** Call `orch_run` with the package id once the package is open, and again each time one of its workers reports. It reads the package's record and does whatever is open, in order: the goldfish (high risk), the executor, the handoff check, the review and its verdict (medium and high risk), one fix cycle after a FAIL, the `ACCEPTED` section, the merge, and the `INTEGRATED` section. It stops when a worker is busy or a decision is needed, and says what to do next; calling it again repeats nothing that is done. Do not start those workers, run those checks or write those sections by hand. Calling it accepts what the worker handed over, so read the report or the review first, and call it only when that satisfies you. To answer a worker's question, or to tell a stopped worker how to go on, pass `message`.

**Doing low-risk work yourself.** Call `orch_run` with `self: true`. It prepares the same folder and branch a worker would get and names the folder: edit and test there, and leave Git alone. Then call `orch_run` with `shown`: for each contract id and spec reference, how it was shown, and `doubt` for anything you are not sure of. It commits, writes the report, runs the handoff check and the package's checks, and goes on to acceptance and merge. When something fails, fix it in the folder and call it with `shown` again. `self: false` hands the work to a worker instead.

**Step 10. Acceptance.** A PASS verdict accepted by the Orchestrator means the package has **met its acceptance bar**; it does not by itself put the package's code into the shipping tree (step 11 does that). Dependent work unlocks only once its prerequisites are accepted **and, where a prerequisite ran in a worktree, integrated** — so a dependent worktree is always branched from a checkpoint that already contains what it depends on.

**Step 11. Merge-back.** The closing step of the same package, never a package of its own: it needs no plan and no board task. It follows only on step 10, and a green run after the merge cannot rescue a FAILed review.

The human authorizes it in one of two modes, recorded in the ledger as a `## Merge authorized` section with `scope: <branch> -> <base>`:

- **`pending`**, the default: the human approves each merge after reviewing the acceptance. Pass their own words as `mergeApproval` to `orch_run`, which records them. Until then the package rests at `AWAITING_INTEGRATION`. The approval covers the accepted commit: when the code changes afterwards, for example to resolve a merge conflict, `orch_run` asks again.
- **`auto`**: the human approved the merge in advance, for one package or a standing batch, and it follows acceptance at once. It counts only when it is recorded, and only for the exact scope it names. Given before the package is accepted, it also covers later changes, as long as they pass the checks. When in doubt, the mode is `pending`.

`orch_run` does the merge. It refuses without the authorization or without the checks' own pass at the branch head (which a later commit makes stale), and undoes a merge that conflicts or breaks a check. After either, it merges the base into the package's worktree and hands that back to whoever did the work, or to a new executor when that one is gone. A conflict is never resolved by discarding a side.

Where a package ships as a pull request, write its title and body with `write-pr`. Nothing in the title, body, commit message or trailers says or implies what tool or model produced the change.

## States and task ledger

`READY`, `IMPLEMENTING`, `REVIEWING`, `ACCEPTED`, `AWAITING_INTEGRATION` (accepted, not yet merged), `INTEGRATED` (merged), `BLOCKED`, `ESCALATED`. A package that ran in a worktree is finished only at `INTEGRATED`.

The task ledger in `.planning/ledger` records each transition as a section headed by the state name (`## ACCEPTED`), with date and report link; `orch_open` and `orch_run` write theirs. Only the Orchestrator writes the ledger; all other roles read it. No code checks this, so never record a state the tools have not reached, such as `INTEGRATED` without a merge. It never amends the decision log or the specs. Transitions of decision items are recorded in the same ledger by item id.

## Worker outcomes

A worker that stops is done, and code checks what that means: an implementation is `ready` when its report is written and its work committed, a plan or decision is `done` when its report is written. What code cannot know, the worker reports with `orch_report`: a verdict, a block, a question. Both end in `<report>.result.json` beside the report; there are no text marker lines to type. A `question` (in `reason`) keeps the worker open until the Orchestrator answers with `orch_run` `message`.

| Kind | Roles | By stopping | With `orch_report` |
| --- | --- | --- | --- |
| `implementation` | Executor (`fragments/implementation.md`) | `ready` | `blocked`, `brief_rejected`, `question` |
| `review` | Reviewer (`fragments/review.md`) | – | `pass`, `fail` (with `cases`), `insufficient`, `question` |
| `goldfish` | Reviewer (`fragments/goldfish.md`) | – | `done` (with `findings`) |
| `other` | Planner, Researcher (`check-drift`) | `done` | `blocked`, `question` |

If something is missing when a worker stops, its session tells it once what, and it goes on. If it stops again, the session records `no_report` with what is missing; a review without a verdict ends here and never counts as a pass. The relay emits `turn_ended` so the Orchestrator can inspect and follow up.
