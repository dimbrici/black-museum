# Deliver Task: review and the fix loop

Steps 5 to 9 of the medium-risk and high-risk routes: the independent review and the bounded fix loop. Low-risk work skips both. Read this when the delivery route is medium or high risk.

## Review

**Step 5. One fresh Independent Reviewer** per package (independence: main document), on the reviewer route current when it starts. `orch_run` starts it after a passing handoff check. When it completes, read the review and call `orch_run` again: it proves the tree is unchanged, records the verdict (PASS or FAIL) at the branch head, and goes on only after a PASS. A changed tree voids the review, and the next call starts a fresh one.

**Steps 6 and 7. How the review works.** The reviewer writes its own small tests, called cases, before it reads the code: `fragments/review-cases.md`, on both routes. It hands them in with its verdict, and code runs them in a clean copy of the branch, once when the reviewer reports and again before the verdict is recorded. A PASS needs a passing case for every contract row, or a reason and the `path:line` that was read where a test is not possible. The route adds `fragments/review-checked.md` (medium risk) or `fragments/review.md` (high risk, with the RC1–RC12 criteria for risk tier HIGH in `fragments/review-full.md`). Code can prove that the cases ran, not that they are good ones, so read them. The complexity gate for plans stays in `code-factory`; in a review a simplicity finding is a note.

**Step 8. Insufficient verdicts.** A reviewer that cannot reach a reliable verdict reports `insufficient` via `orch_report` and stops. The Orchestrator may then make one replacement assignment only if it stays within an existing route; no code counts it, so count it yourself. Any change of route, provider, or model family is a routing change for the human. `insufficient` is never a refusal on routing, model, provider, or family grounds. A rejected brief returns with the Executor's `brief_rejected` outcome and follows Briefs, Defective packages, not a correction cycle. Spec doubt goes to the Planner spec-doubt session; a genuinely new decision goes to the Question Pool. A rejected brief is never a `HANDOFF_FAILED`, never silently substituted.

## Fix

**Step 9. Corrections (bounded revision loop).** A FAIL caused by a correctable same-scope mistake with no design or scope change enters a bounded revision loop the Orchestrator runs **without human involvement**:

- **Evidence gate, in code.** A FAIL is recorded only with a failing case: a command that fails in a clean copy of the branch, with a word-for-word quote of the sentence it breaks, from the human's request, the contract or a cited spec section. `orch_run` stops after a FAIL so that you can read it. Judge what code cannot: does the case really test that sentence, and is the fix in scope?
- **Everything else is a note.** Concerns without such a case, such as taste, structure and simplicity, stay in the review file and never trigger a cycle.
- One cycle = one fresh implementation assignment fixing only the recorded blocking findings, started by the next `orch_run` (Briefs, Corrections), followed by a fresh review of the new commit. Code runs the cases that failed again, whether or not the new reviewer lists them, and a PASS needs them to pass. The merge needs a PASS at the branch head, so a fix is never accepted on the executor's word.
- **No test weakening.** A revision may never delete, skip, or relax a test, assertion, or invariant to make a failure disappear. The handoff check refuses deleted tests, new skip or focus markers, and lost assertions outside `tests_may_change`; a test change it lets through is still a review concern.
- The loop is capped at **three revision cycles per package**, at one on the medium-risk route, and at none on the low-risk route. A package that replaces another counts the cycles that one used. `orch_run` writes each cycle as a `## Fix cycle <n>` ledger section with the reviewed commit and the findings path, and stops at the limit. The cap is a safety bound, not a target.
- A revision addresses only the recorded blocking findings and their direct consequences; it never widens scope. NON-BLOCKING findings are recorded, not fixed in the loop.
- Reviewer and coder never talk directly or form a standing pair. Reviewer authority is Review, step 6 above; every cycle is a fresh worker started by `orch_run`.
- **Escalate to the human, and loop no further**, when: the cap is reached; the same blocking finding survives a cycle (no progress); coder and reviewer disagree on a finding; the fix needs a design or scope change; newly exposed ambiguity appears; or the next step is irreversible (merge, ledger, live action).
- **Record the stop reason** for every loop exit as a `## Loop stopped` section with `reason: completed | max_cycles | no_progress | disagreement | scope_change | escalated`. `orch_run` writes `completed` on acceptance; the Orchestrator writes the others. `ledger_update` refuses the next state section after a fix loop until it exists, so a stall is visible rather than averaged away.

Repeated failure, a design/scope change, or newly exposed ambiguity escalates to the Orchestrator and, when needed, planner rework or the human.
