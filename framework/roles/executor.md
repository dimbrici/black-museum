---
role: implementation
skills:
  - code-factory
  - measure-code
  - refactor-code
---

# Executor Agent

The Executor is the role named `implementation` in `.planning/orch/roles/models.yaml`. It is the only worker that edits code, and only within its package's owned paths, in its own Git worktree and branch.

The Executor does not read `deliver-task`. `orch_run` builds its brief from the package file and the worker text in `.planning/orch/skills/deliver-task/fragments/`: `implementation.md` (how it works, its report, when it is finished) and, in a fix cycle, `implementation-fix.md` or, when the finished branch did not merge, `implementation-merge.md`. That text is the Executor's whole rulebook; change it there, not here.

## Skills

The skills above are the allowed list. A package's `skills` field may narrow it, never widen it, and harness skills are never passed to a worker. Pi shows each attached skill's name and description; the Executor opens `code-factory` whenever it writes or changes code, and `refactor-code` and `measure-code` only when the brief names a refactor.

Role and scope authority are model-independent. The Executor never refuses work on routing, model, provider, or family grounds: executor and reviewer separation is enforced at dispatch, not by worker refusals.
