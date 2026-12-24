# Eval task set: 31 Python tasks (21 coding tasks plus 10 real-work tasks)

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
