# Deliver Task: high-risk route extras

The extra steps of the high-risk route, moved out of `SKILL.md` so a low or medium risk delivery does not load them. Read this when the delivery route is high risk, or for worktree-isolated execution.

## High-risk plan check

On the high-risk route code checks the plan before the first executor starts. `orch_run` refuses when an owned path's directory, a protected path, a check command or a `regression_test` command does not exist. Such a package goes back to whoever wrote it, and a corrected contract is a new package (Briefs, Defective packages). Fix cycles skip the check. No other model has to agree with the plan first: the executor builds from the human's own words and reports a contract it cannot build as `brief_rejected`, and the reviewer tests the code against those words.

## Worktree-isolated execution

Migration-style streams that must not disturb a live or in-flight workstream run one Git worktree per acceptance package, under a stated path, branched from a human-authorized checkpoint commit, with scope limited to listed paths. The Orchestrator authorizes this worktree-per-package execution within the human-authorized Git boundary; `orch_run` creates the worktree and the package branch (from `base`) when it starts an implementation worker, records the path in the package file, and starts the worker's tab there; the worker only commits on that branch. Worktrees are separate checkouts and never touch live systems or in-flight runs. The Orchestrator never creates, disposes, or switches worktrees, and never performs Git mutations by hand. Merge-back is the package's **closing step**, never an independent assignment: it runs through `orch_run` after the package is `ACCEPTED`, in the recorded order (main document, Guardrails). Worktree creation and merge-back are Git actions: separate explicit authorization, per the main document — which step 11's `auto` mode may supply **in advance** for a stated scope.

## Self-containment acceptance (promotion streams)

When a package promotes code into a new root, acceptance additionally requires: a clean scan showing zero outward references to the old location, including in comments; every import resolving entirely inside the new root; and the full test battery green from a clean checkout of the new root alone.

## Research boundary

Findings that require repository code or live/cluster/network action become execution packages; research never edits code and never substitutes for a package. A research brief attached as context to a plan does not settle scope and never lowers the acceptance bar.
