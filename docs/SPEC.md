# Black Museum: the rules that must keep holding

These rules hold for every package, whatever it changes. A reviewer checks each change against
them, in the changed code and in the unchanged code it calls, and names the rule and the line when
one is broken. A change that alters a rule on purpose changes this file in the same pull request.

Each rule is a heading, `R<number>: <name>`, and one sentence that can be proved false. "Kept in"
names the code that keeps it, "Test" the test that tries many cases against it. A number is never
used again for another rule. Text outside the rules is not checked.

## R1: Merges need approval

A package merges only with a recorded approval for its branch and its target, and an approval of finished code covers that commit only; after a package has been accepted, no later words count as an approval in advance.

Kept in: `framework/helpers/merge_package.py`, `pi-extensions/lib/run-package.ts`

Test: `pi-extensions/test/package-life.test.mjs`, `pi-extensions/test/run-package.test.mjs`, `framework/helpers/tests/test_spec_properties.py`

## R2: Merges need the hand-in check

A package merges only when the hand-in check passed on the exact commit that is merged.

Kept in: `framework/helpers/merge_package.py`

Test: `pi-extensions/test/package-life.test.mjs`, `framework/helpers/tests/test_spec_properties.py`

## R3: Merges above low risk need a review

On the medium-risk and high-risk routes a package merges only when a review passed on the exact commit that is merged.

Kept in: `framework/helpers/merge_package.py`

Test: `pi-extensions/test/package-life.test.mjs`, `framework/helpers/tests/test_spec_properties.py`

## R4: A verdict needs cases that bear it out

A review is recorded as a pass only when every contract row has a case and no case fails when code runs it again, and as a fail only when a case fails.

Kept in: `framework/helpers/review_cases.py`, `framework/helpers/record_review.py`

Test: `framework/helpers/tests/test_spec_properties.py`

## R5: Only the promised files change

A package merges only when every file it changed is among its owned paths and none is among its protected paths.

Kept in: `framework/helpers/merge_package.py`, `framework/helpers/package_file.py`

Test: `framework/helpers/tests/test_spec_properties.py`

## R6: A failed merge leaves the target as it was

When a merge conflicts, is stopped, or makes a passing check fail, the target branch ends at the commit it started from, with no merge left open.

Kept in: `framework/helpers/merge_package.py`

Test: `framework/helpers/tests/test_spec_properties.py`

## R7: Every check passes at the hand-in

The hand-in check is ready only when every command in the package's `checks` exits with 0 on the committed work.

Known gap: a repository that takes `battery` out of its list of checks switches this off. The hand-in then says so.

Kept in: `framework/helpers/check_report.py`, `framework/helpers/change_checks.py`

Test: `framework/helpers/tests/test_spec_properties.py`

## R8: The route never goes down

The route of a package, and of a package that replaces it, is never lower than one it was on before.

Kept in: `framework/helpers/choose_route.py`, `framework/helpers/open_package.py`

Test: `pi-extensions/test/package-life.test.mjs`, `framework/helpers/tests/test_spec_properties.py`

## R9: Fix cycles are limited

After a failed review, code starts no fix cycle on the low-risk route, at most one on the medium-risk route and at most three on the high-risk route, and the cycles of the packages it replaces count too.

Known gap: the count is read from the ledger, so editing the ledger by hand changes it.

Kept in: `pi-extensions/lib/next-step.ts`, `pi-extensions/lib/run-package.ts`, `framework/helpers/package_file.py`

Test: `pi-extensions/test/package-life.test.mjs`, `pi-extensions/test/next-step.test.mjs`

## R10: A package can always end

From every state, a package can still reach its merge or a question that someone has to answer.

Known gap: nothing limits how often a worker that vanished is started again.

Kept in: `pi-extensions/lib/next-step.ts`, `pi-extensions/lib/run-package.ts`

Test: `pi-extensions/test/package-life.test.mjs`

## R11: A high-risk plan is checked before code

On the high-risk route no worker starts the implementation before the plan was read back and matched, unless a check raised the route after the code existed.

Kept in: `pi-extensions/lib/next-step.ts`, `framework/helpers/build_brief.py`

Test: `pi-extensions/test/next-step.test.mjs`

## R12: High risk gets another model family

When the risk is HIGH, or a path or a check raised the route to high-risk, the reviewer's model family differs from the executor's.

Kept in: `framework/helpers/check_family.py`

Test: `framework/helpers/tests/test_spec_properties.py`

## R13: A package file is written once

Opening a package never changes the file of another one: a correction is a new package that names the one it replaces.

Kept in: `framework/helpers/open_package.py`

Test: `framework/helpers/tests/test_spec_properties.py`

## R14: The Orchestrator edits only its own package

The guard refuses every `edit` and `write` of the Orchestrator outside the folder of a low-risk package it does itself.

Known gap: a shell command can write a file. The guard stops mistakes, not intent.

Kept in: `pi-extensions/lib/guard.mjs`, `pi-extensions/guard.ts`

Test: `pi-extensions/test/guard.test.mjs`

## R15: Only the human changes the checks

The guard refuses every `edit` and `write` by any role on the list of checks and its scripts.

Known gap: a shell command such as `sed -i` is let through.

Kept in: `pi-extensions/lib/guard.mjs`

Test: `pi-extensions/test/guard.test.mjs`

## R16: No hand-in while a command runs

A worker's work or verdict is not handed in while a command it started with `run_command` still runs.

Kept in: `pi-extensions/orch-report.ts`, `pi-extensions/lib/run-store.mjs`

Test: `pi-extensions/test/worker-idle.test.mjs`

## R17: Someone acts when a worker stands still

When a worker stands still, a watcher will wake it or the Orchestrator has been told.

Kept in: `pi-extensions/lib/relay-script.mjs`, `pi-extensions/lib/run-relay.mjs`

Test: `pi-extensions/test/worker-idle.test.mjs`

## R18: A saved bug is never changed

Learning a lesson writes each bug file once and never writes it again.

Known gap: an edit by hand is only reported, by `bm lessons learn`, and only against a committed version.

Kept in: `pi-extensions/lib/lessons.ts`

Test: `pi-extensions/test/lessons.test.mjs`

## R19: A judged bug is kept

No step of bm removes a bug file or a verdict file, or writes one of them again, also when the judge rejects the bug or cannot be asked.

Kept in: `pi-extensions/lib/lessons.ts`, `pi-extensions/lib/lesson-judge.ts`

Test: `pi-extensions/test/lesson-judge-kept.test.mjs`
