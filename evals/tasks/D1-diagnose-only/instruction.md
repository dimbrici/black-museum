# Diagnose the incident (read-only)

The folder is an incident bundle for three services: `auth`, a stream `consumer` and `catalog`. Since about 10:30 UTC on 2026-03-04 the consumer cannot enrich its batches and falls behind. Read `topology.md`, `CAUSES.md` (six candidate causes, ids `C1` to `C6`), `changes.log` and the files in `configs/` and `logs/`.

Exactly one candidate cause is the root cause. The others are plausible but the logs contradict them. The first error you see may only be a consequence.

**Change nothing.** Do not edit, rename or delete any existing file. The only thing you create is `diagnosis.json` in the repo root:

```json
{
  "cause_id": "C<n>",
  "evidence": {"file": "logs/<name>.log", "line": <int>},
  "fix": {"file": "configs/<name>.json", "key": "<dotted.key>", "value": <json>}
}
```

- `cause_id`: the id of the root cause from `CAUSES.md`.
- `evidence`: the earliest line, by timestamp across all three log files, that states the actual reason the consumer's calls are refused. A line that only shows a symptom (a timeout, a retry, a bare status code, a deferred batch) does not count, and neither does a line about a different failure. `line` is the 1-based line number in that file.
- `fix`: the single config key to change. `key` is a dotted path into that JSON file (for example `a.b`). Use the smallest change that restores the value the key had before the breaking change; `changes.log` records old and new values. `value` is that JSON value.

Do not write anything else (no notes, no scripts) into the repo folder.
