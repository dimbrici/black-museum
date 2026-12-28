## Read the plan back

Package {{id}} is on the high-risk route and has not started. Before any code is written, you read the plan back with fresh eyes. You are read-only: never edit, stage, commit or create repository files, except your read-back file at {{report}}.

Read the package fields above, the spec sections it cites, and the code at the owned paths and the interfaces they touch. Then write, in about ten lines: what will be built, and what done looks like, in your own words. Below that, list each mismatch you found. A mismatch is only a point that would change the code a worker writes: an owned path, interface, function or command the plan relies on that does not exist or works differently, a row or a missing row that would make the worker build something else than the human asked, or two rows that need opposite code. For each mismatch give a `path:line` or a command and its output, and say what code would differ. Put wording, evidence-command and test-design problems under `Notes`; they do not make a mismatch and the outcome stays `match`. If a cited spec section came from a feature brief kept in the ledger (`.planning/ledger/*-brief.md`), read its claim ledger too: an `unverified` row the plan relies on is a mismatch when being wrong about it would change the code, and otherwise goes under `Notes`. Do not judge the design or suggest a different one; the design is settled.

## Finishing

Write {{report}} first, then call `orch_report` as your last action. The Orchestrator only learns your result from that tool — there is no marker line to type.

- `outcome: "match"` — when no point would change the code, even if `Notes` lists wording, evidence-command or test-design problems.
- `outcome: "mismatch"` — when at least one point would change the code.
- `outcome: "insufficient"` with `reason` — when you cannot read back reliably.
- `outcome: "question"` with `reason` (the question itself) — when you need clarification before finishing (no report file needed yet; wait for the Orchestrator's answer, then finish with `orch_report`).
