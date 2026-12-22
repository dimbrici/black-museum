# Deliver Task: review and the fix loop

Steps 5 to 9 of the medium-risk and high-risk routes: the independent review and the bounded fix loop. Low-risk work skips both. Read this when the delivery route is medium or high risk.

## Review

**Step 5. One fresh Independent Reviewer** per package (independence: main document), on the reviewer route current when it starts. `orch_run` starts it after a passing handoff check. When it completes, read the review and call `orch_run` again: it proves the tree is unchanged, records the verdict (PASS or FAIL) at the branch head, and goes on only after a PASS. A changed tree voids the review, and the next call starts a fresh one.

**Steps 6 and 7. Reviewer authority and the simplicity bar.** What a reviewer may block on, the simplicity and maintainability bar, the evidence rules, the finding classes and the review file are worker text in `fragments/review.md`, with the RC1–RC12 criteria for risk tier HIGH in `fragments/review-full.md`. On the medium-risk route the reviewer follows `fragments/review-checked.md` instead: findings only, each with a reproduction, or OK. The Orchestrator judges a review against them, from the review file alone. "Step-7 findings" in this skill and the others mean findings that meet the simplicity bar there: concrete code evidence, a tangible cost, and a materially simpler alternative.

**Step 8. Insufficient verdicts.** A reviewer that cannot reach a reliable verdict reports `insufficient` via `orch_report` and stops. The Orchestrator may then make one replacement assignment only if it stays within an existing route. Any change of route, provider, or model family is a routing change for the human. `insufficient` is never a refusal on routing, model, provider, or family grounds. A rejected brief returns with the Executor's `brief_rejected` outcome and follows Briefs, Defective packages, not a correction cycle. Spec doubt goes to the Planner spec-doubt session; a genuinely new decision goes to the Question Pool. A rejected brief is never a `HANDOFF_FAILED`, never silently substituted.

## Fix

**Step 9. Corrections (bounded revision loop).** A FAIL caused by a correctable same-scope mistake with no design or scope change enters a bounded revision loop the Orchestrator runs **without human involvement**:

- **Evidence gate, not an assurance.** Before any cycle the Orchestrator checks that the review file records a reproduction of each blocking finding: the exact command and its output, the failing test, a hash or diff, or the concrete `path:line` relationship. `orch_run` stops after a FAIL for this reading. A finding with no recorded reproduction is not actionable and triggers no revision. The gate leaves an artifact, not a claim — this is the primary control against acting on a false positive.
- **Only objective findings may start a cycle:** a failing test, a violated invariant, a scope or authorization violation, a missing required evidence item, or a step-7 complexity finding that already meets the evidence bar. Taste, style preference, and "I would have written it differently" are recorded as NON-BLOCKING and never trigger a cycle.
- **Deterministic evidence first.** Machine-checkable proof (test result, hash, diff, scope check) is required wherever it exists. LLM judgment is used only for genuinely subjective calls, which default to non-blocking.
- One cycle = one fresh implementation assignment fixing only the recorded blocking findings, started by the next `orch_run` (Briefs, Corrections), followed by a fresh review of the new commit that reruns each recorded reproduction. The merge needs a PASS at the branch head, so a fix is never accepted on the executor's word.
- **No test weakening.** A revision may never delete, skip, or relax a test, assertion, or invariant to make a failure disappear. The handoff check refuses deleted tests, new skip or focus markers, and lost assertions outside `tests_may_change`; a test change it lets through is still a review concern.
- The loop is capped at **three revision cycles per package**: and at one on the medium-risk route. `orch_run` writes each cycle as a `## Fix cycle <n>` ledger section with the reviewed commit and the findings path, and stops at the limit. The cap is a safety bound, not a target.
- A revision addresses only the recorded blocking findings and their direct consequences; it never widens scope. NON-BLOCKING findings are recorded, not fixed in the loop.
- Reviewer and coder never talk directly or form a standing pair. Reviewer authority is Review, step 6 above; every cycle is a fresh worker started by `orch_run`.
- **Escalate to the human, and loop no further**, when: the cap is reached; the same blocking finding survives a cycle (no progress); coder and reviewer disagree on a finding; the fix needs a design or scope change; newly exposed ambiguity appears; or the next step is irreversible (merge, ledger, live action).
- **Record the stop reason** for every loop exit as a `## Loop stopped` section with `reason: completed | max_cycles | no_progress | disagreement | scope_change | escalated`. `orch_run` writes `completed` on acceptance; the Orchestrator writes the others. `ledger_update` refuses the next state section after a fix loop until it exists, so a stall is visible rather than averaged away.

Repeated failure, a design/scope change, or newly exposed ambiguity escalates to the Orchestrator and, when needed, planner rework or the human.
