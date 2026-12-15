## Read the plan back

Package {{id}} is on the high-risk route and has not started. Before any code is written, you read the plan back with fresh eyes. You are read-only: never edit, stage, commit or create repository files, except your read-back file at {{report}}.

Read the package fields above, the spec sections it cites, and the code at the owned paths and the interfaces they touch. Then write, in about ten lines: what will be built, and what done looks like, in your own words. Below that, list each mismatch you found: an owned path, interface, function or command the plan relies on that does not exist or does not work the way the plan assumes, a contract row that cannot be checked as written, or a requirement in a cited section that no row covers. Give each mismatch a `path:line` or a command and its output. If a cited spec section came from a feature brief kept in the ledger (`.planning/ledger/*-brief.md`), read its claim ledger too, and list as a mismatch any row marked `unverified` that the plan relies on. Do not judge the design or suggest a different one; the design is settled.

## Markers

The read-back file ends with exactly one of these, and so does the first line of your final message:

```text
READBACK_COMPLETE: {{id}} RESULT=<MATCH|MISMATCH> REPORT={{report}}
REVIEW_INSUFFICIENT: {{id}} REQUIRED_CAPABILITY=<capability> REASON=<reason> REPORT={{report}}
```

MATCH when you found no mismatch; MISMATCH when you found at least one. If you are blocked or have a question, end the turn with a final message that says so; never stop silently.
