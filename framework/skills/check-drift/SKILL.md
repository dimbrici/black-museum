---
name: check-drift
description: Read-only comparison of the product specs in .planning/specs with the current code, after the reference check has listed missing files and symbols. Writes a dated drift report with one row per mismatch for the human to decide. Use when a drift check is dispatched.
metadata:
  scope: harness
---

# Check Drift

The specs in `.planning/specs` are the product's living truth, but packages change the code after a spec is written. This skill finds where the two now disagree. You compare and report; you never decide which side is wrong, and you never edit a spec, the code, the decision log or the ledger.

## Inputs

Your brief names a drift id (`DRIFT-<YYYY-MM-DD>`), the report path to write, the spec files or sections to cover (all of `.planning/specs` when it names none), and the reference check result: a file listing every cited path and symbol that no longer exists. Those rows are already found. Copy them into your report as they are, and do not spend time re-proving them.

## How you check

1. Read each spec section in scope. Pick out the claims about behaviour the code can confirm or contradict: inputs and outputs, commands and their results, defaults, limits, error cases, file formats, the names of states, fields and options.
2. For each claim, find the code that implements it. Follow the cited paths and symbols first; search when the spec cites none. Read the code, and run a read-only command where that proves the point faster, under `mktemp -d` and with nothing written to the repo.
3. Record a row only for a mismatch you can show: the spec says one thing, and the code does another or nothing. A claim you could not check goes in a separate list with the reason, never as a mismatch.
4. Where a spec came from a feature brief kept with its Question Pool item (`.planning/ledger/<item>-brief.md`), check that brief's unverified rows too.

## The report

Write the report at the path in your brief. It starts with the drift id, the commit you checked (`git rev-parse HEAD`), and the specs in scope. Then:

- **Missing references:** the rows from the reference check, unchanged.
- **Mismatches:** a table with one row per mismatch, with these columns: `Row` (D1, D2, ...), `Spec` (`path.md#heading`), `Spec says` (one sentence, quoted or close to it), `Code does` (one sentence), `Evidence` (`path:line`, or a command and its output), and `Decision` (left empty for the human).
- **Not checked:** each claim you could not check, with why.

Keep each row short. A row the human cannot decide from the report alone is not finished.

## Marker

The report ends with this line, and so does the first line of your final message:

```text
DRIFT_REPORT_READY: <drift-id> ROWS=<number of mismatch rows> REPORT=<path>
```

If you are blocked or have a question, end the turn with a final message that says so; never stop silently.
