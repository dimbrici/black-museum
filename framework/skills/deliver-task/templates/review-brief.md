# review-brief template (Planner-authored or direct → Reviewer)

Short, package-specific. The reviewer's standing rules — output criteria, finding classes, report sections — live in `deliver-task`, Review (Reviewer standing rules); this brief carries only the package variables. Written per `.planning/orch/skills/deliver-task/templates/brief-rules.md`. Authorship, the gate and self-check, and defective-direct-brief handling follow `deliver-task`, Briefs.

## R1 — Package identity

- Package/lane id.
- Base branch name + the base the diff runs against. Never a commit hash: the reviewer runs `git rev-parse` itself, records the commit in its RC1 header, and the Orchestrator compares it with the implementation report (mismatch = baseline drift, stop).

## R2 — Change under review

- Diff range (branch + base, stated as a range to reproduce from live commands).
- Declared/owned files and protected files, as explicit lists.

## R3 — Contract rows

- The contract-item inventory copied from the task brief: identifiers, concise item text, one row per item; and the risk tier.
- The spec sections from the package file's `specs`. The reviewer reads them and checks that the code meets them and that the contract rows cover them; a missed requirement blocks (`deliver-task`, step 6).

## R4 — Report and marker

- Report path.
- Exact end-marker line: `REVIEW_COMPLETE: <ID> RESULT=<PASS|FAIL> REPORT=<path>`, or `REVIEW_INSUFFICIENT: <ID> REQUIRED_CAPABILITY=<capability> REASON=<reason> REPORT=<path>` per `deliver-task`, Markers (Reviewer).
- Callback line to the Orchestrator.
- Final message rule: the reviewer writes the review file at the report path, then ends its turn with a final message whose first line is the exact marker line, followed by a short summary pointing to the review file. The marker never appears only in the file. If blocked or asking a question, the reviewer ends the turn with a final message that says so.

## R5 — Pointers

- `deliver-task`, Review (Reviewer standing rules): standing review rules, the standard review, and RC1–RC12 with the report sections for HIGH-risk reviews.
- Review skill: `review-structure`, diff mode.
- Refactoring reviews additionally name the specific skill ids and modes (`brief-rules.md`).

## FORBIDDEN in this brief (gate rejects; see `brief-rules.md`)

Routing/model/provider/family content; hand-typed commit hashes; verdict language or expected findings; refusal authority on routing/model grounds.

## Revision-cycle variant

For a re-review, the Orchestrator dispatches via `fix-brief.md`: the original review brief plus links to the recorded findings/reproductions, no new content.
