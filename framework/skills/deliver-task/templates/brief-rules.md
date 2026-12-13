# brief-rules — how to write execution and review briefs

This document is the single construction checklist for task and review briefs, whether Planner-authored or direct. Authorship, the gate and self-check, and defective-direct-brief handling live in `deliver-task`, Briefs. It is policy: changes need human approval plus independent review. The "Task brief" and "Review brief" sections below are each marked; the task-brief rules also govern correction briefs for the executor (inheritance below). The planner brief (Orchestrator → planner) is not governed here; it keeps its own short forbidden lines in its template `.planning/orch/skills/deliver-task/templates/plan-brief.md`.

## Task brief — required items

Every task brief (and every correction's original brief) carries exactly these items:

1. Objective and settled behavior, with the spec sections the package implements, or none and why.
2. Writable/owned boundaries and protected files/actions.
3. Acceptance checks and proportionate evidence.
4. Prohibited actions.
5. Risk tier (risk never selects a model; see `house-rules`, Risk).
6. Callback/report requirements (exact marker line, report path). The worker's final message is its report: the relay captures it when the turn ends, so the brief asks for the marker line inside that final message, not only in a report file.

Correction briefs inherit these rules: the original task brief plus links to the recorded findings/reproductions, filled by the Orchestrator with no new content.

## Review brief — required items

Every review brief carries the package-specific variables only — standing review rules live in `deliver-task`, Review (Reviewer standing rules):

Package id; branch + base (never a commit hash); diff range; declared/owned vs protected files; contract rows; the cited spec sections; risk; report path and exact marker; pointer to the review skill (below). Which items apply is marked per brief; correction reviews reuse the original review brief plus finding links.

## Explicit skill ids

Briefs name framework skills by **id** and optional section or mode (for example `code-factory`, `deliver-task#Start`, `review-structure` diff mode), never by hand-written `.planning/orch/skills/...` paths. Role cards bind each role's skills in front matter and launch tooling resolves them to installed `SKILL.md` paths explicitly (no auto-discovery from `.agents/skills`).

- Implementation briefs name `code-factory`.
- Reviewer briefs name `review-structure`, diff mode, alongside the review requirements in `deliver-task`, Review (Reviewer standing rules).
- Refactor work names the specific skill ids and modes (`review-structure` diff vs discover vs boundaries mode, `refactor-code` only for an authorized executor assignment, `measure-code`, `sketch-design`).

## Forbidden list (a brief containing any of these fails the gate)

- Routing, model, provider, or family content of any kind.
- Hand-typed commit hashes. Pin capture is branch name + pasted command output, never retyped. The reviewer records the commit in its header; the Orchestrator compares it with the implementation report and stops on mismatch as baseline drift.
- Verdict language or expected findings.
- Refusal authority on routing/model grounds for any agent.
- Overriding role invariants (executor worktree isolation, reviewer read-only).

## Gate behavior

Both authorship paths use this checklist. Apply `deliver-task`, Briefs, for the Planner-authored gate, the direct-brief self-check, and the defective-direct-brief path. That section owns the behavior; this document adds no checklist or gate.
