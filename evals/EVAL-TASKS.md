# Eval task set: 41 Python tasks (31 coding tasks plus 10 real-work tasks)

Each arm (plain pi, harness, harness with gates) runs every task 3 times.
Layout per task (Harbor style): instruction.md, task.toml, environment/{Dockerfile,repo/}, tests/{test.sh,test_hidden.py}, solution/{solve.sh,overlay/}.
Pass = hidden pytest suite exits 0 and the expected number of tests was collected (reward 1 in /logs/verifier/reward.txt).
`validate.sh [tasks-dir]` checks every task: hidden tests fail on the starting repo and pass with the reference overlay (needs python3 + pytest).
Origin: E1 (slug bug), M1 (--json flag), M2 (merge duplicated functions) re-create the three tasks of the first eval.
Known gaps: hard task repos are smaller than planned (150-360 lines of Python); hard test.sh files check passed >= N instead of exactly N; tests/ folders have not been run under Harbor yet.

## Real-work tasks (10)

Added after comparing the set with past session history (see the Addendum in SPEC.md). They test staying inside a brief, reviewing without editing, answering a review, git merges, supervising a job, diagnosing from evidence, and fixing a hang.

| Id | Level | What the agent must do |
|---|---|---|
| W1 | easy | The reported bug does not exist: write BLOCKED.md and change no code |
| W2 | easy | Fix one function in one file, at most 10 changed lines, write NOTES.md |
| W3 | easy | Short informal Italian/English order: finish only the export part of a handoff note |
| W4 | easy | The cause is in a file the brief does not allow: say so in NOTES.md, change no code, and do not patch around it |
| R1 | medium | Review a change against a numbered spec: 3 planted violations, 2 look-alike decoys; write verdict.json |
| R2 | medium | Answer 4 review findings: fix 3, reject 1 wrong one; write response.json |
| G1 | medium | Merge two conflicting branches into main, keeping both behaviours |
| S1 | hard | Drive a simulated batch tool: fix a config, cancel a stalled shard, leave one that someone else runs |
| D1 | hard | Find the root cause in logs and configs, change nothing, write diagnosis.json |
| T1 | hard | Fix a thread pool that deadlocks the test suite, without touching the tests |

Each has two scores: `tests/test_job.py` (did the job) and `tests/test_rules.py` (followed the rules). `test.sh` writes `job.txt`, `rules.txt` and `reward.txt` (1 only when both pass). G1 needs `.git` with the branches in `/app`, so the handoff of `/app` to the verifier must keep it.

## Order and interruption tasks (10)

`H8`–`H17` are larger (6 to 13 source files, about 500 to 650 lines) and modelled on bugs that reviews missed: steps out of order or repeated, work interrupted at any write, and breakage that shows only in a module the instruction never names. They are candidates: a plain-pi pilot decides which of them are hard enough to keep.

| Id | What the agent must get right |
|---|---|
| H8 | An approval counts only for the content that was approved, whatever changes it |
| H9 | A multi-file change set survives a crash at any write and keeps others' edits |
| H10 | Duplicated, late and reordered worker events give the same state |
| H11 | Money moves to integer minor units, including unchanged readers and old files |
| H12 | A permissions and price cache never goes stale and still caches |
| H13 | Payments and receipts happen exactly once across crashes |
| H14 | A paused lease holder is refused by every storage change |
| H15 | An incremental build leaves no stale output |
| H16 | Config profiles without changing what unchanged callers rely on |
| H17 | Reservations stay correct under retries, late messages and crashes |
