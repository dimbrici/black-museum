# Actions that still require human approval

Canonical source: the **Authorization** section of the `house-rules` skill (`../SKILL.md`, beside this
folder), covering its paragraphs **Authorization**, **Repository and operations safety**, and **Auth-gated
checks**. This file is a working copy for agents who are not given that section. If the two disagree, the
house-rules Authorization section wins and this file is out of date — report the drift, do not act on the stale line.

## How to use it

This list is **closed**. Actions on it stop and ask. Actions not on it default to **proceed and
report** — that is the whole point of `house-rules/SKILL.md`, Never block on the human, and an unlisted action is not a reason to stall.

"Asking" is never a halt: state the blocked action and its exact scope inside your report, mark the
dependent work unconfirmed, finish what is not blocked, and return. See `house-rules/SKILL.md`, Never block on the human (Never halt).

## The list

### Repository writes

- Any repository edit when no authorization covering that file exists (authorization is per scope, not general).
- Any file outside the scope named in the brief or request.
- Any file you are not the sole writable owner of.
- Overwriting or deleting a file you did not create, including a pre-existing or unexplained diff.
- Editing policy: role documents, workflow skills, brief rules, routing assignments that change invariants.

### Git

- Commit, stage, reset, clean, stash, rebase, amend, tag, force-push.
- Creating, disposing of, or switching worktrees or branches.
- Any merge or merge-back. Merge-back runs only through `orch_merge_back`, with the authorization recorded in the ledger.

### Live, deployment, cluster

- Any live-cluster, deployment, migration, or production action.
- Any command against a real cluster, namespace, or host (authorized separately, per action and scope).
- Deploying an extension or anything under `~/.pi/agent/extensions/` (Gate 1 / QP-009 authority).

### Secrets and credentials

- Reading, printing, copying, or transmitting `.env` contents, Kubernetes Secret values, tokens, or
  credential material — each case needs its own explicit authorization.
- A live check that requires credentials stops at the boundary and reports `AUTH_REQUIRED` /
  `AUTH_HTTP_BLOCKED`; never hunt, guess, or work around a credential.

### Network and installation

- Network access for research: defaults to none, authorized per brief.
- Installing, upgrading, or removing packages, global tools, or system dependencies.

### Scope, ownership, and ambiguity

- Changing a settled product or architecture decision, or resolving an open one yourself.
- Approving your own work, or reviewing what you implemented.
- Deciding a routing, provider, or model change.

## Standing authorizations — these do NOT need asking

- Orchestrator `.planning/ledger` writes for task and decision-item state.
- Architect sole-writer bookkeeping: triage records, conformance outcomes, conflict rulings, dissent,
  integration, supersession.
- Batch-approved integration scope, exactly as approved and no wider than approved.
- Your own report file, inside the path the brief names.
- The scope grant already given in the brief. Re-confirming it is the defect this skill exists to stop.

## What is never on this list

Read-only inspection (`read`, `grep`, `git log`, `git status`, `git diff`), running the project's
existing offline tests, drafting a report, or choosing between equivalent implementations. These
proceed without asking.
