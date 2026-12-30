# Evals

Task sets for comparing coding setups on the same work. This folder holds the tasks, the script that checks them and the [image](image/README.md) that runs `bm` on them; the engine that runs them (anyeval) lives outside this repository.

## Layout

Each task is a folder under `tasks/`, named by difficulty and number: `E1`–`E7` easy, `M1`–`M7` medium, `H1`–`H17` hard. The real-work tasks are `W1`–`W4` (easy), `R1`, `R2`, `G1` (medium) and `S1`, `D1`, `T1` (hard); see `EVAL-TASKS.md`.

```text
tasks/E1-slugify-punctuation/
├── instruction.md        what the model is asked to do
├── task.toml             metadata
├── environment/
│   ├── Dockerfile        python:3.12-slim
│   └── repo/             starting code with a bug or missing feature (its tests fail on purpose)
├── tests/
│   ├── test.sh           runs the hidden tests, writes the reward
│   └── test_hidden.py    tests the model never sees
└── solution/
    ├── solve.sh
    └── overlay/          files that fix the repo (reference answer)
```

A run passes when the hidden pytest suite exits 0 and pytest collected the expected number of tests. `E1`, `M1` and `M2` recreate the three tasks of the first eval. `SPEC.md` is the spec the tasks were written from; `EVAL-TASKS.md` describes the set.

## Validate

Needs Python 3.12 with `pytest`, and optionally a `timeout` command (without one, `validate.sh` falls back to Python).

```bash
bash evals/validate.sh evals/tasks
```

For every task it checks that the hidden tests fail on the starting repo and pass once `solution/overlay` is applied. A correct run prints 41 `OK` lines. Tasks with git state have `environment/setup.sh`; `validate.sh` runs it in the temporary copy.

## Why the checks skip this folder

The starting repos fail their tests on purpose, and the hidden tests only make sense next to a repo copy. Pre-commit hooks therefore skip `evals/tasks/` (the privacy grep still reads it), the test suites only run the folders they list, and the package whitelist in `package.json` leaves it out of the published tarball.
