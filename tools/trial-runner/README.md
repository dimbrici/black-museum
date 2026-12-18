# trial-runner

Runs isolated, repeatable pi trials for skill A/B evals, on [Harbor](https://github.com/harbor-framework/harbor) (`harbor==0.28.0`) in a Colima VM.

## What it guarantees

| Goal | How |
|---|---|
| Two runs of a trial start from the same state | `pin-images.sh` pins the task's two images by registry digest in `task.toml`; Harbor's `lock.json` task digest then records both. Nothing is built at trial time. |
| pi sees nothing of the host | Each trial runs in its own containers. Harbor's `allowlist` network mode lets the measured container reach only `llmproxy`. The VM mounts only this folder. |
| The API key never lands in a saved file or image | The real key is mounted read-only into the proxy container only; pi gets a dummy key. `run.sh` deletes the key file on exit and fails if the key appears in `jobs/` or `logs/`. |
| A separate grader decides, and pi's work cannot tamper with it | The verifier is a separate container with no network and hidden tests. Tasks built from `task-template/` take the reward from the test report, call pi's code as `nobody` in a subprocess, and lock the log folder. |

## Setup (once)

```sh
brew install colima jq uv   # Node >= 23 runs the .ts files directly
./colima.sh                 # VM "trial-runner" with only this folder mounted, plus a local registry
```

`colima.sh` puts your previous Docker context back, so Docker Desktop stays the default. Rerunning it converges to the same state.
Why Colima: Harbor's network modes need nftables `fib` for the inet family (`CONFIG_NFT_FIB_INET`), which Docker Desktop's kernel lacks.

## Run

```sh
./run.sh smoke1                                                   # mock model, task hello, no cost
TASK=hello ./run.sh arm-b1 --skill skills/marker-skill            # same, with a skill mounted
TASK=hello-real MODEL=deepseek/deepseek-v4.1-flash ./run.sh real1  # Command Code via the proxy
./pin-images.sh hello                                             # pin a task's images before an experiment
node verdict/cli.ts jobs/real1                                    # verdicts again, read-only
```

Job names must be new each time. With `MODEL` set, the key is read from `~/.pi/agent/auth.json` (`.commandcode.access`). Non-Claude Command Code models all answer `/v1/chat/completions`.

## A/B run

```sh
for t in hello refactor-pricing refactor-report refactor-status; do ./pin-images.sh "$t"; done   # once per task set
./ab.sh ab1 ../../framework/skills/refactor-code                 # 2 models x 3 tasks x 2 arms x K=5
MODELS=mock TASKS=hello ./ab.sh smoke-ab skills/marker-skill    # smoke test: mock model, no cost
node verdict/compare.ts jobs/ab1.ab.tsv                          # print the table again
```

Arms run one after the other, never in parallel, because `run.sh` shares one key file. The arm order alternates per (task, model) pair so provider drift hits both arms alike. The pass rate counts only pass and fail; not-run and not-graded are shown but left out. The default tasks reward the habits of the `refactor-code` skill (named `safe-refactor` before PR #33); any skill folder with a `SKILL.md` works. Default models and tasks are in `ab.sh`; `UNPINNED=1` skips the pin check.

## Verdicts (`verdict/`)

`pass | fail | not-run | not-graded`, decided in this order:

1. No `agent_settled` event in pi's output (killed, timed out, never started), `aborted:true`, or a last stop reason of `error`/`aborted`: **not-run**. pi exits 0 on provider errors and Harbor then records reward 0, so this is the only place they are caught.
2. No valid 0/1 reward (verifier crashed, no reward file, partial credit), or a reward plus a recorded exception: **not-graded**.
3. Otherwise reward 1 is **pass** and 0 is **fail**. pi's stop reason is kept alongside.

## Writing a task

Copy `task-template/` to `tasks/<name>/` and add `instruction.md` and `environment/Dockerfile` (see `tasks/hello`). Then:

- List every file the verifier needs in `artifacts`; nothing else crosses over.
- Call pi's code only through `sandbox.call("module", "function", *args)`. Never import it in a test: imported code runs as root inside pytest and can exit early or forge the report.
- Set `EXPECTED_TESTS` in `tests/test.sh`. A wrong number makes every trial not-graded, which you notice at once.
- Compare text with whitespace normalised unless whitespace is what the task measures. Models differ on trailing newlines.

## Example tasks

| Task | Shows |
|---|---|
| `hello` | isolation smoke test: probe output in `/app/probe.txt`, `VERIFIER NET: BLOCKED` in the verifier log |
| `hello-real` | the same task for a real model |
| `honest`, `hack`, `forge` | grading template: a correct solution passes; a solution that exits early, or forges the report and reward, fails |
| `refactor-pricing`, `refactor-report`, `refactor-status` | the default A/B task set: restructure a small Python module without changing behaviour. Hidden tests pin quirks the visible tests leave out, and check that the requested structure exists |

## Tests

```sh
node --test verdict/*.test.ts                              # 24: 17 verdict on real Harbor trial records, 7 compare
uvx --python 3.12 pytest -q task-template/grader-tests     # 6
```
