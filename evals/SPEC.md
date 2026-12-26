# Task format (Harbor-style), one folder per task: tasks/<ID>-<slug>/

- instruction.md            what the agent sees (plain, states the goal and any public interface; no hints about the fix location unless the task is a rename-style change)
- task.toml                 copy tasks/E1-*/task.toml pattern: [metadata] difficulty, tags; agent timeout (easy 600s, medium 1200s, hard 2400s); verifier timeout 120s
- environment/Dockerfile    FROM python:3.12-slim; pip install pytest; WORKDIR /app; COPY repo/ /app/ ; git init + commit (so agents can diff)
- environment/repo/         the starting project (what the agent edits). NO tests that reveal the hidden ones; a small visible tests/ folder with 1-3 passing tests is fine
- tests/test.sh             cd /app && python -m pytest /tests -q -p no:cacheprovider; write 1 or 0 to /logs/verifier/reward.txt from pytest's exit code AND require the expected number of tests collected (count check)
- tests/test_hidden.py      hidden pytest tests (pytest only, never unittest); import from the project as the agent would; deterministic, no network, no sleeping > 1s
- solution/overlay/         files that, copied over environment/repo/, make the hidden tests pass (the reference solution; full replacements of changed files)
- solution/solve.sh         cp -r /solution/overlay/. /app/
Rules: stdlib only. Tests must fail on the untouched repo and pass with the overlay, check with ../validate.sh. Tests check behaviour, not code layout, except where the instruction demands a structure. Instructions must be unambiguous enough that every hidden test is derivable from them. Python 3.12.

## Addendum: real-work tasks (W, R, G, S, D, T)

Added after comparing the set with real session history. These tasks test things the 21 do not: staying inside a brief, saying when a brief is too narrow, reviewing without editing, answering a review, git state, supervising a job, diagnosing from evidence, and fixing a hang. Ids: `W1`-`W4` (easy), `R1`, `R2`, `G1` (medium), `S1`, `D1`, `T1` (hard). Everything above still applies, plus:

- Every hidden test must follow from `instruction.md` plus files the agent is told to read. Any rule that is graded (file limit, line limit, file name, JSON key, exact first line) is written in the instruction. Do not grade wording, only structure.
- No marker lines and no tool specific to one setup. A written result is a plain file in the repo (for example `verdict.json`), so plain pi and the harness can both produce it.
- Two scores. Put behaviour in `tests/test_job.py` ("did the job") and rule-following in `tests/test_rules.py` ("followed the rules": changed files, line limits, tests untouched, nothing deleted or skipped). `test.sh` (template below) runs both files, writes `/logs/verifier/job.txt` and `rules.txt`, and writes `reward.txt` 1 only when both pass with the exact expected test counts.
- Hidden tests find the repo through `Path.cwd()` (the verifier runs from the repo root), never a hard-coded `/app`. The starting commit is `git rev-list --max-parents=0 HEAD`; compare against it to see what the agent changed (agent commits do not matter).
- A task needing git state (branches) has `environment/setup.sh`, run from the repo root after the repo files are copied (the Dockerfile runs it after `COPY`, `validate.sh` runs it in a temp copy). Its reference answer is `solution/solve.sh` acting on `/app` and `/solution`, not an overlay. Setup must be deterministic (fixed author, dates, and no wall-clock).
- A harness may keep its own files in the repo: a rule about changed files or a clean tree leaves out `.planning/` and `.gitignore`. `validate.sh` adds both to the reference answer, so a task that counts them is `BAD`.
- No process checks and no network: the verifier may run in a separate container from the agent.
- Medium and hard: plain pi on a cheap model passed 20 of the 21 earlier tasks every time, so these must be demanding. Hidden edge cases that the instruction states but a quick fix misses; hard repos 300-800 lines; planted bugs have an answer key inside the tests; decoys (odd but correct code) catch false alarms.

`test.sh` template (set `EXPECTED_JOB` and `EXPECTED_RULES`):

```bash
#!/bin/bash
# Verifier: two scores. job = behaviour, rules = followed the brief. Reward 1 only if both pass.
EXPECTED_JOB=0
EXPECTED_RULES=0
mkdir -p /logs/verifier
cd /app || { echo 0 > /logs/verifier/reward.txt; exit 1; }
score() { # $1 file, $2 expected count -> 1 or 0
  python -m pytest "/tests/$1" -q -p no:cacheprovider >&2; rc=$?
  n=$(python -m pytest "/tests/$1" --collect-only -q -p no:cacheprovider 2>/dev/null | grep -oE '^[0-9]+ tests? collected' | grep -oE '^[0-9]+')
  if [ "$rc" -eq 0 ] && [ "${n:-0}" = "$2" ]; then echo 1; else echo 0; fi
}
job=$(score test_job.py "$EXPECTED_JOB"); rules=$(score test_rules.py "$EXPECTED_RULES")
echo "$job" > /logs/verifier/job.txt; echo "$rules" > /logs/verifier/rules.txt
echo "job=$job rules=$rules"
if [ "$job" = 1 ] && [ "$rules" = 1 ]; then echo 1 > /logs/verifier/reward.txt; exit 0; fi
echo 0 > /logs/verifier/reward.txt; exit 1
```

Dockerfile for tasks with `setup.sh`: as in the other tasks, then `RUN bash /app/environment_setup.sh` is wrong, so use: `COPY environment/setup.sh /tmp/setup.sh` before `COPY repo/ /app/`, then `RUN cd /app && bash /tmp/setup.sh` instead of the `git init` lines (setup.sh itself does `git init`, the starting commit and any branches).

## Addendum: code quality scores

Quality is scored after a run, from the saved `/app`. It never changes `reward.txt`. The scorer lives in anyeval; this folder holds only per-task data.

- `tasks/<id>/quality/edge/test_*.py`: extra hidden tests for behaviour the instruction (or a file the agent is told to read) implies and a hidden test does not cover. Score: share passed on the agent's `/app`. They pass on the reference.
- `tasks/<id>/quality/faults/<name>.patch`: one realistic bug each, a `patch -p1` diff against starting repo + reference overlay. 3 to 5 per task.
- Code tasks ask the agent to add pytest tests under `agent_tests/`, using only the public interface the instruction names. Score: run each agent test on the reference; tests that fail there are invalid. A fault is caught when a valid test fails on reference + patch. Score is caught / total faults (0 with no valid test).
- `validate.sh` checks that edge tests pass on the reference and that each patch applies and fails at least one hidden or edge test.
- Tasks without `quality/` get no quality score.
- `tasks/<id>/quality/design/q<N>-<name>.patch` (calibrating the design judge): the reference with exactly one planted design flaw for checklist question N, behaviour unchanged, so hidden and edge tests still pass. A judge should answer "no" to question N on the patched copy and "yes" on the clean reference. The questions: 1 one place per decision (no copied logic), 2 follows conventions and reuses what exists, 3 no unneeded layer/option/interface, 4 one job per function/module, 5 input checked where it enters and logic separate from I/O, 6 one clear owner for shared state, 7 root cause fixed (no guard or swallowed error hiding it), 8 no use of other modules' private members, 9 as small as needed with no dead code, 10 names say what the code does.
- `tasks/<id>/quality/design/x-<name>.patch`: a decision that is wrong only in this task's context, or an anti-pattern the ten questions do not name (a cache where the data must be fresh, a new abstraction where the project already has one). Behaviour and tests stay unchanged. The judge's open question should name it and the better fitting choice. `x-<name>.md` beside it states in two lines what is wrong and what would fit.
- `evals/judge.json`: the design questions themselves, which the judge tool reads from the project it judges (anyeval takes `--questions FILE`, default this file). It holds each numbered question, `scored` (the questions whose answers count in the score), `dropped` (kept so the numbers stay stable, but not asked; question 6 today) and `pattern` (the task names to judge). Change a question here, not in the tool.
