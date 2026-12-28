# plan-brief template (Orchestrator → planner)

Target size: ~40 lines. The Orchestrator fills each section; anything not listed here does not go into a planner brief. The planner does not write task or review briefs: it writes package files, and `orch_run` builds the briefs from them.

## P1 — Task (what to produce)

- Package/lane id and plan report output path (passed verbatim as `reportPath`). When finished, write the plan report and stop. Call `orch_report` only when you cannot finish (`blocked` with `reason`) or have a question (`question` with `reason`).
- Downstream report path for each package file (exact; it goes into the package file's `report`).
- One paragraph of intent: what change and why. No implementation instructions.

## P2 — Evidence pointers (paths only, planner reads them)

- Plan/spec/decision/report/ledger paths the planner must ground the brief in.
- Base branch name + the command the planner must run to capture the head (`git rev-parse <branch>`); the planner pastes output, never retypes.

## P3 — Boundaries (explicit lists)

- Write ceiling (exact paths, or read-only with no repository writes).
- Explicit non-goals. Authorization held by Orchestrator (no live/cluster/Git unless stated).

## P4 — Contract shape to author

- Open choices already known (one contract row each; the request itself is not repeated in rows), interpreter/PATH lines, and the executor report path for each package.

## FORBIDDEN in planner briefs (gate rejects; Orchestrator never rewrites)

Routing/model/provider/family content of any kind; hand-typed commit hashes; review duties, verdict language, or correction-cycle counts; refusal authority on routing/model grounds.

## Planner's job (stated in every brief)

Verify every pin from live command output, write the brief to the output path, report each verification result. Do not verify test outcomes (reviewer's job). Do not soften duties.
