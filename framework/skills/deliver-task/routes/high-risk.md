# Deliver Task: high-risk route extras

The extra steps of the high-risk route, moved out of `SKILL.md` so a low or medium risk delivery does not load them. Read this when the delivery route is high risk, or for worktree-isolated execution.

## High-risk plan check

On the high-risk route nothing is implemented until the plan has been checked. First, code: `orch_dispatch` refuses the implementation dispatch when an owned path's directory, a protected path, a check command or a `regression_test` command does not exist. Then a fresh reviewer reads the plan back: dispatch the reviewer role with the package id and `readback`. It writes, in about ten lines, what will be built and what done looks like, lists each mismatch with the code, and ends with `READBACK_COMPLETE: <ID> RESULT=<MATCH|MISMATCH>`. The Orchestrator compares that with the package objective. When both agree and the result is MATCH, it appends a `## Plan checked` ledger section with `result: match` and the read-back path; the implementation dispatch is refused until the last such section says so. A mismatch or a failed check goes back to whoever wrote the package, and a corrected contract is a new package (Briefs, Defective packages). Fix cycles skip the plan check.

## Worktree-isolated execution

Migration-style streams that must not disturb a live or in-flight workstream run one Git worktree per acceptance package, under a stated path, branched from a human-authorized checkpoint commit, with scope limited to listed paths. The Orchestrator authorizes and dispatches this worktree-per-package execution within the human-authorized Git boundary; `orch_dispatch` creates the worktree and the package branch (from `base`) when it starts an implementation worker, records the path in the package file, and starts the worker's tab there; the worker only commits on that branch. Worktrees are separate checkouts and never touch live systems or in-flight runs. Except on the low-risk fast track, the Orchestrator never creates, disposes, or switches worktrees, and never performs Git mutations by hand. Merge-back is the package's **closing step**, never an independent assignment: it runs through `orch_merge_back` after the package is `ACCEPTED`, in the recorded order (main document, Guardrails). Worktree creation and merge-back are Git actions: separate explicit authorization, per the main document — which step 11's `auto` mode may supply **in advance** for a stated scope.

## Self-containment acceptance (promotion streams)

When a package promotes code into a new root, acceptance additionally requires: a clean scan showing zero outward references to the old location, including in comments; every import resolving entirely inside the new root; and the full test battery green from a clean checkout of the new root alone.

## Research boundary

Findings that require repository code or live/cluster/network action become execution packages; research never edits code and never substitutes for a package. A research brief attached as context to a plan does not settle scope and never lowers the acceptance bar.

