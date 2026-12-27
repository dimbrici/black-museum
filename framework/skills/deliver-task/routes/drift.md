# Deliver Task: drift check

The periodic drift check, moved out of `SKILL.md`. Read this when a batch of packages reaches `INTEGRATED` or the human asks for a drift check.

## Drift check

Specs in `.planning/specs` and the rules in `.planning/spec/SPEC.md` stay true only if someone compares them with the code after packages land. Run a drift check when a batch of packages reaches `INTEGRATED`, and whenever the human asks for one.

1. **References, in code.** Run `orch_check_spec_refs`. It lists every file path and symbol a spec cites that no longer exists, and writes the list to `.planning/drift/<YYYY-MM-DD>-refs.md`.
2. **Behaviour, by the Researcher.** Dispatch one fresh Researcher with `check-drift` and a short brief: the drift id `DRIFT-<YYYY-MM-DD>`, the report path `.planning/drift/<YYYY-MM-DD>.md`, the reference list, and the spec sections in scope (the `specs` of the batch's packages, or all of `.planning/specs` and `.planning/spec/SPEC.md` when the human asked for a full check). It finishes by calling `orch_report`.
3. **The human decides each row.** Present the missing references and the mismatch rows. For each row the human says which side is wrong. A wrong spec becomes a Question Pool item (`settle-question`); wrong code becomes a package here; a row that is not drift needs nothing. Record each call in the ledger under the drift id, in a `## Decided` section with one line per row: `D1: spec -> <item id>`, `D2: code -> <package id>`, `D3: none`.

The drift check never edits a spec or the code. Rows the human has not decided stay open; name them in the next drift check's brief.
