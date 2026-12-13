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

This lifecycle is the Full delivery weight (`house-rules`, Classify and route, Delivery weight). Light work skips it: one worker does the task and tests plus the repository checks are the proof. Light work goes from `IMPLEMENTING` straight to `ACCEPTED`: the Orchestrator accepts it on the worker's report once the tests and repository checks named there have passed and `orch_check_handoff` says ready, which includes the report's Spec coverage section (Briefs). The ledger links that report as the evidence.

## Plan

The Planner is required under `house-rules`, Classify and route. Authorship and defective-direct-brief rework follow Briefs below. The Orchestrator supplies intent and evidence pointers; the checklist is `.planning/orch/skills/deliver-task/templates/brief-rules.md`.

The planner partitions the settled specification (`.planning/specs`, produced by the decision workflow) into acceptance packages (Plan, step 1): each package the smallest slice that is independently useful, testable, and reviewable — small enough for the assigned executor route to deliver, big enough to be worth a review. Executor capability constrains package granularity only, not acceptance criteria, risk tier, or evidence. Where granularity and risk conflict, risk and the settled spec win. It never lowers the acceptance bar, which is fixed by the settled spec. The planner records the breakdown in a plan report (working artifact under the reports convention, cross-linked by ID; never canonical), surfaces spec doubt instead of improvising, and never redesigns.

**Spec-doubt sessions.** If the planner spots spec drift or ambiguity, the Orchestrator convenes a bounded session between planner and architect: one round per issue. The planner folds clarifications back into the plan report before any dispatch. The outcome is recorded as clarification (plan report updated; specs, decision log, and ledger unchanged — proceed) or as a genuinely new decision, which enters the Question Pool for normal triage — never bypassing it. The planner never improvises scope or design. The Orchestrator facilitates and records; it does not judge content.

### Package sizing

**Step 1. Size the package.** Review occurs once per coherent acceptance package, not once per executor checkpoint. A package ends at the smallest independently useful exercised behavior boundary — not an internal helper, file, or checkpoint — and may contain related executor checkpoints under one objective, authorization, risk, and ownership. There is no fixed file or task minimum; the package takes its highest actual consequence/risk.

**Step 2. Include the first consumer.** When a helper, abstraction, schema, or foundation has a known first consumer, include that first integration in the same package whenever objective, authorization, ownership, dependencies, and reviewability permit; if the next package would mostly repeat the same behavioral tests or assumptions, merge them. The step-1 "smallest independently useful" boundary governs any merge-or-split call.

**Step 3. Split when required.** Split for an unresolved decision, different authorization or ownership, live action, separate security boundary, substantially different objective, or loss of executor/reviewer comprehensibility.

**Step 4. Keep the package provisional.** The executor keeps focused tests and boundaries green at checkpoints, but the package remains provisional until review. Review immediately before handoff to another owner, package, or downstream consumer — never between a foundation and its first integration inside one package (step 2) — or when a shared interface, HIGH risk, live/deployment/security/privacy/identity/authorization, concurrency/retry/cancellation/recovery, scope, or design boundary is crossed.

## Briefs

This section governs execution-lane task briefs and review briefs. It does not change the Planner-brief template (Orchestrator to Planner) or decision-side briefs. `.planning/orch/skills/deliver-task/templates/brief-rules.md` is the single checklist: required items, explicit skill ids (resolved at launch; no auto-discovery), and the forbidden list. Templates: `.planning/orch/skills/deliver-task/templates/task-brief.md` and `review-brief.md`.

**Authorship.** When the trigger in `house-rules`, Classify and route holds, the Planner authors the task brief and the review brief. Otherwise the Orchestrator authors a direct task brief and review brief, and may still call a Planner when a brief is hard to get right. Short duration or small effort never overrides the trigger. Direct briefs follow the same checklist; review briefs carry package variables only, never verdict language or expected findings.

**Gate.** The Orchestrator checks a Planner-authored brief against `brief-rules.md`. It passes the brief or rejects it back to the Planner with a reason; it never rewrites it. For a direct brief, the Orchestrator checks its own brief against the same checklist before dispatch. This self-check is checklist conformance, not acceptance of the work. Independent review of the work is unchanged.

**Defective direct briefs.** The Orchestrator corrects a draft that fails the pre-dispatch self-check as part of drafting. If that failure shows the work is not clear and bounded, a Planner trigger holds and Classification and planning applies. A direct brief found deficient after it passed the self-check is not patched in place. The Orchestrator calls a Planner to intervene and rework it. The Orchestrator records the wrong judgment call to skip the Planner through its existing ledger responsibility (States and task ledger). An Executor's `BRIEF_REJECTED`, a Reviewer finding traced to the brief, or the Orchestrator's own later discovery can each start this path. The reworked brief is Planner-authored and must pass the Orchestrator gate above. Unresolved design returns to the decision workflow; Planner intervention never redesigns settled requirements. A brief defect never enters a correction-brief cycle.

**Correction exception.** Task and review briefs are Planner-authored or direct; corrections reuse already-approved text. The Orchestrator fills the fixed `.planning/orch/skills/deliver-task/templates/fix-brief.md` with links only: the original task brief plus recorded findings/reproductions for the Executor, and the original review brief plus the same links for a fresh Reviewer in a revision cycle. It adds no new instructions, findings content, or scope. Human authorization boundaries, independent Executor/Reviewer review (and, for HIGH-risk work, family separation at dispatch) remain unchanged. No role, template, or approval gate is added.

Briefs stay concise: commands may be chosen within the authorized scope and recorded in the report; architecture is settled by the human-facing workflow. Before dispatch, the Orchestrator verifies baseline, scope, authorization, risk route, acceptance criteria, and provider readiness (Routing in the main document). For review dispatch, the brief follows `review-brief.md` (package id, branch + base — never a commit hash, diff range, declared/protected files, contract rows, risk, report/marker, the review skill id); `orch_dispatch` takes the package id for a review: for HIGH-risk work it refuses a reviewer route of the same model family as the implementation route, and it records the tree for `orch_check_review` (Review). Before a review is dispatched, `orch_check_handoff` must say ready (with `reReview` in a correction cycle). It checks the marker, the head commit named in the report, a clean worktree, an idle or gone executor, a claim per contract row, the spec coverage (below), that no test was weakened (Fix), that each `regression_test` fails on the base and passes on the branch, that only owned paths changed, and that no secret was added. Two things stay with the Orchestrator: the report raises no open contract doubt, and no revision cycle is running in that worktree.

**Package file.** Before dispatch, the Orchestrator creates `.planning/ledger/<ID>.package.yaml` once with `ledger_update`: `id`, `objective`, `risk`, `base`, `branch`, optional `worktree`, `owned_paths`, optional `protected_paths`, `contract` rows (`id`, `claim`, `evidence`), `checks` (the battery), `report`, and optional `executor`, `route` and `skills`. A contract row for a bug fix may carry `regression_test`, a command that must fail on the old code and pass on the new. Paths where tests may legitimately change are listed in `tests_may_change`. It also names the spec sections the package implements, in `specs` (`.planning/specs/<file>.md#<heading>`), or says why there are none, in `specs_none`; a package file without one of them is refused. The handoff check and the merge read it. A change of contract is a new package id, not an edit.

**Spec coverage.** Every executor report has a `Spec coverage` section. For each section named in `specs` it lists the requirements the change touches and the evidence for each (test, command, `path:line`). The handoff check refuses a report whose section does not name every cited spec section, or a cited section that does not exist. The contract rows come from those sections; a requirement in a cited section that no row covers is a brief defect, found by the reviewer on Full work (step 6).

## Start

### Worktree-isolated execution

Migration-style streams that must not disturb a live or in-flight workstream run one Git worktree per acceptance package, under a stated path, branched from a human-authorized checkpoint commit, with scope limited to listed paths. The Orchestrator authorizes and dispatches this worktree-per-package execution within the human-authorized Git boundary; the assigned worker performs the Git mutations. Worktrees are separate checkouts and never touch live systems or in-flight runs. The Orchestrator never creates, disposes, or switches worktrees, and never performs Git mutations by hand. Merge-back is the package's **closing step**, never an independent assignment: it runs through `orch_merge_back` after the package is `ACCEPTED`, in the recorded order (main document, Guardrails). Worktree creation and merge-back are Git actions: separate explicit authorization, per the main document — which step 11's `auto` mode may supply **in advance** for a stated scope.

### Self-containment acceptance (promotion streams)

When a package promotes code into a new root, acceptance additionally requires: a clean scan showing zero outward references to the old location, including in comments; every import resolving entirely inside the new root; and the full test battery green from a clean checkout of the new root alone.

### Research boundary

Findings that require repository code or live/cluster/network action become execution packages; research never edits code and never substitutes for a package. A research brief attached as context to a plan does not settle scope and never lowers the acceptance bar.

## Review

**Step 5. Dispatch one fresh Independent Reviewer**, for the package (independence: main document), using the reviewer route current at dispatch time, not an assumed permanent model.

**Step 6. Reviewer authority.** The reviewer may block only for: package-required behavior or tests; writable/owned files; explicitly protected files; authorization or prohibited-action violations; an unexpected file clearly attributable to the package; a flagged executor assumption that breaks requirements; a requirement in a section named in the package's `specs` that the code does not meet or that no contract row covers (the reviewer reads those sections, not only the contract rows); or a blocking complexity/maintainability finding (step 7). Unrelated historical or pre-existing dirty-file differences are nonblocking observations. The reviewer reports PASS or FAIL to the Orchestrator.

**Step 7. Simplicity and maintainability assessment.** The reviewer independently assesses simplicity, maintainability, comprehensibility, and unnecessary overengineering — including whether a materially simpler in-scope solution could satisfy the same requirements without weakening safety or correctness, and whether passing tests prove the required behavior. A blocking complexity/maintainability finding must cite concrete code or design evidence, a tangible maintenance, testability, or reliability cost, and a materially simpler alternative or a clear simplification direction; style preference or merely different implementation taste is nonblocking. Findings stay proportionate to the evidence and never motivate unsafe minimalism, scope changes, architectural redesign, or speculative rewrites outside the package. "Step-7 findings" and "the step-7 bar" in this skill and the other skill documents mean findings meeting this bar.

**Step 8. Insufficient verdicts.** If the reviewer cannot produce a reliable verdict, or identifies a capability gap shown by the work itself, it reports `REVIEW_INSUFFICIENT` with the required capability and stops; it never reroutes or silently substitutes a model. The Orchestrator may then make one replacement assignment only if it stays within an existing route. Any change of route, provider, or model family is a routing change for the human. `REVIEW_INSUFFICIENT` is never a refusal on routing, model, provider, or family grounds. A rejected brief returns to the Orchestrator with the Executor's `BRIEF_REJECTED` marker (defined in Markers (Executor) below). A defective direct brief follows Briefs, Defective direct briefs above, not a correction cycle. Spec doubt goes to the Planner spec-doubt session; a genuinely new decision goes to the Question Pool. A rejected brief is never a `HANDOFF_FAILED`, never silently substituted.

### Reviewer standing rules

#### Evidence and review boundary (snapshot rules — authoritative statement)

1. Default to the executor's existing isolated worktree read-only or a `git archive` copy under `mktemp`; never create a worktree. The header names which review location is used. Review the package's committed/owned range, not "the whole tree".
2. The review brief names branch + base, never a commit hash. Run `git rev-parse` for the reviewed commit and record it in the RC1 header; the Orchestrator compares it with the implementation report and a mismatch stops the work as baseline drift.
3. Record the source checkout's `HEAD` and `git status --porcelain` before and after (identical). Record SHA-256 values for every declared file before and after (identical). A full-tree manifest is required only for HIGH-risk packages.
4. Run tests with cache writing suppressed (for example, `python -B`) or on a copy. Keep probes and scratch work under `mktemp`; leave no `__pycache__` or artifact residue in the reviewed tree.
5. A shared-tree review is an exception: say so in the header, prove only the declared file set, and list differences elsewhere without judging them. The review file is the sole write into the repository; scratch work lives under `mktemp`.

#### Findings — required classes and fields

Split findings into **BLOCKING**, **NON-BLOCKING**, and **CONTRACT-DEFECT**. Keep contract defects (the contract itself is impossible or inconsistent) in their own class, never as a conditional verdict.

- A runtime/contract defect identifies reachable input or state, the code path, and the violated behavior. A passing suite does not disprove an untested path.
- A structural regression identifies a present ownership, coupling, or complexity cost. No runtime crash is required. Cite code, show the concrete cost, and check the strongest counterargument. It is blocking only when the simplicity/maintainability bar above is met: concrete evidence, tangible maintenance/testability cost, and a materially simpler alternative. Style taste is never blocking.
- An optional design opportunity has uncertain payoff and is always non-blocking; never disguise it as a defect.

Every finding carries `origin` (introduced | worsened | pre_existing | unknown), `confidence` (supported | needs_verification), blocking yes/no, file:line, and the smallest useful fix. Structural findings also state "what NOT to change" when there is over-refactor risk. A finding that cites no contract item is NON-BLOCKING; out-of-scope observations are observations only.

For structural findings, give this chain in order: (1) observation — the concrete relationship, not a smell name; (2) cost — what becomes harder to change/test/operate; (3) context — nearby owners, callers, project constraints; (4) counterargument — the best reason the current design is justified, tested; (5) smallest fix — local change + its trade-off.

#### Review duties beyond re-running tests

1. **Re-run acceptance suites independently**; record exact commands + results. Redo at least one destructive probe on a temp copy.
2. **Test-adequacy challenge:** for each acceptance test, ask "would this test still pass if the required behavior were removed?" Prove non-unique pins by disabling only the mechanism under test.
3. **Doc-vs-code honesty:** every claim in the package's docs/reports is checked against an actual code anchor; overclaims are findings.
4. **Simplicity/maintainability:** assess against the bar above.
5. **Preserve guards:** before calling any check/guard unnecessary, you must examine writers, failure modes, and concurrency. Uncertain = leave it and note why.

No fixed finding quota. A clean change is a valid outcome — do not manufacture findings to appear thorough.

#### Standard review (the default)

A short review file is enough when the work is not HIGH risk: the reviewed commit and base, one line per contract item with PASS, FAIL or NOT-VERIFIED and how it was checked, any BLOCKING findings with a reproduction, what was not inspected, and the end marker. The duties above still apply; the long criteria below do not. Use them when the risk is HIGH or the brief asks for them.

#### Review-output acceptance criteria (RC1–RC12) — HIGH risk, or when the brief asks

For these reviews the review file must satisfy every criterion below. The Orchestrator checks them from the review file alone, without redoing the review.

- **RC1 — Header and scope:** name the reviewed commit (from your own `git rev-parse` capture) and base, diff range, contract path, and declared file set, separating owned from protected files. All fields are present.
- **RC2 — Contract rows:** include the complete contract-item inventory (identifiers and concise item text) and its count, with one row per item and status exactly PASS, FAIL, or NOT-VERIFIED. The row count equals the inventory count.
- **RC3 — Evidence labels:** label every row's evidence either "reproduced" with the command, exit code, and result line, or "read from the executor report" with a report location. A pre-existing-test citation also states how that test exercises the delivered path.
- **RC4 — Guard or redundancy receipt:** a "guard exists" or "redundant" claim includes a mutation or distinguishing-input receipt and shows the red result.
- **RC5 — Finding classes and fields:** separate BLOCKING, NON-BLOCKING, and CONTRACT-DEFECT findings per the Findings section. Each finding has origin, file:line, and smallest fix; contract defects are their own class and are never phrased as a conditional verdict.
- **RC6 — Blocking evidence:** each BLOCKING finding names the contract item row it breaks and includes a reproduction. Findings that cite no contract item are NON-BLOCKING; out-of-scope observations are observations only.
- **RC7 — Integrity line:** state whether you looked for test weakening, hard-coding or special-casing of a test, and bypassed guards, and state specifically what you found.
- **RC8 — Verdict and marker:** PASS only when every row passes and there are zero BLOCKING findings; FAIL when there is at least one BLOCKING finding. The verdict matches the rows and finding classes. The last line is exactly the `REVIEW_COMPLETE` verdict marker, with the casing and form defined below; when RC12 applies, the last line is the defined `REVIEW_INSUFFICIENT` marker instead.
- **RC9 — Non-modification proof:** include the proof required by the Evidence and review boundary section: review location, identical before/after source HEAD and status, and identical before/after hashes for the declared file set; use a full-tree manifest only for HIGH risk.
- **RC10 — Coverage gaps:** state what was not inspected and why. Partial coverage with no findings is not a clean review.
- **RC11 — Simplicity and maintainability:** assess per the bar above and the review skill's Mode A, ordered by risk. "None found" is valid. Every simplicity/maintainability finding cites code.
- **RC12 — Insufficient review:** if a row cannot be filled because of a real reviewer limit — a capability gap shown by the work itself, or provider outage — name the missing item and reason and end with `REVIEW_INSUFFICIENT`, not a thin PASS or FAIL. Never use it as a refusal on routing, model, provider, or family grounds. Do not use it for work that is not ready for review; that goes to the Orchestrator.

#### Report sections (full reviews)

Verdict (PASS/FAIL + what the verdict does/doesn't cover) · header and snapshot identity · contract-item rows · command battery with results · findings by required class · integrity line · **coverage gaps: what you did NOT inspect and why** (partial coverage + empty findings is NOT a clean review) · risks · blocked-check (no credentials/network/cluster/Git actions). Attribute old bugs found in touched code as `pre_existing`, not as the change's fault.

## Fix

**Step 9. Corrections (bounded revision loop).** A FAIL caused by a correctable same-scope mistake with no design or scope change enters a bounded revision loop the Orchestrator runs **without human involvement**:

- **Evidence gate, not an assurance.** Before any cycle the Orchestrator records a reproduction of each blocking finding: the exact command and its output, the failing test, a hash or diff, or the concrete `path:line` relationship. A finding with no recorded reproduction is not actionable and triggers no revision. The gate leaves an artifact, not a claim — this is the primary control against acting on a false positive.
- **Only objective findings may start a cycle:** a failing test, a violated invariant, a scope or authorization violation, a missing required evidence item, or a step-7 complexity finding that already meets the evidence bar. Taste, style preference, and "I would have written it differently" are recorded as NON-BLOCKING and never trigger a cycle.
- **Deterministic evidence first.** Machine-checkable proof (test result, hash, diff, scope check) is required wherever it exists. LLM judgment is used only for genuinely subjective calls, which default to non-blocking.
- One cycle = one fresh implementation assignment fixing only the recorded blocking findings, dispatched via `.planning/orch/skills/deliver-task/templates/fix-brief.md` (Orchestrator-filled, links only), followed by a re-run of each recorded reproduction. A fresh independent review per Review above follows only when the risk is HIGH or a finding could not be reproduced mechanically; otherwise the passing reproductions plus the repository checks are the final check.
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

Execution states: `PLANNING` (when Planner work is needed; see `house-rules`, Classify and route, and Briefs above), `READY`, `AUTHORIZED`, `IMPLEMENTING`, `READY_FOR_REVIEW`, `REVIEWING`, `ACCEPTED`, `AWAITING_INTEGRATION` (accepted, worktree branch not yet merged — the resting state of a `pending` merge), `INTEGRATED` (step 11 done), `BLOCKED`, `ESCALATED`. Light work never enters `READY_FOR_REVIEW` or `REVIEWING` (see the top of this skill). `ACCEPTED` alone is not a finished package: a worktree package is finished only at `INTEGRATED`. The Orchestrator keeps a lean task ledger in `.planning/ledger` — package, state, date, report link — recording every package state transition through to `INTEGRATED` as a section headed by the state name (`## ACCEPTED`) (a worktree package is finished there, not at `ACCEPTED`). Only the Orchestrator writes it; all other roles read. It sits alongside the decision log and the spec artifact (`.planning/decisions`, `.planning/specs`) and never amends them. Decision-item transitions are recorded in the same ledger by item ID (decision doc, States).

## Markers

The markers each role emits are below.

### Executor (implementation)

Every Executor report ends with exactly one marker defined here.

- `IMPLEMENTATION_READY_FOR_REVIEW: <ID> REPORT=<path>` only when every contract item is implemented, committed, and reported, the report's Spec coverage section covers every cited spec section (Briefs), and nothing is blocked.
- `IMPLEMENTATION_BLOCKED: <ID> REASON=<reason> REPORT=<path>` when implementation has started but cannot be completed.
- `BRIEF_REJECTED: <ID> REASON=<reason> REPORT=<path>` for a contradictory or unimplementable brief, with evidence in the report.

A blocked or rejected report must never end with the ready marker.

The final message of the Executor's turn is what the Orchestrator receives. Its first line is the exact marker line, and the message is the report or a summary pointing to the report file at the brief's report path. The report file may end with the same marker, but the marker never appears only in the file. If the Executor is blocked or has a question, it ends the turn with a final message that says so; it never stops silently.

### Reviewer

```text
REVIEW_COMPLETE: <ID> RESULT=<PASS|FAIL> REPORT=<path>
REVIEW_INSUFFICIENT: <ID> REQUIRED_CAPABILITY=<capability> REASON=<reason> REPORT=<path>
```

`REVIEW_INSUFFICIENT` marks a capability gap shown by the work itself (RC12), never a refusal on routing or model grounds.

The review file still ends with its marker (RC8). After writing it, the reviewer ends its turn with a final message whose first line is the same exact marker line, followed by a short summary pointing to the review file; the Orchestrator receives that message, so the marker never appears only in the file. If the reviewer is blocked or has a question, it ends the turn with a final message that says so; it never stops silently.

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
