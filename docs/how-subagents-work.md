# How subagents work

The Orchestrator hands work to subagents (workers) and goes on with its own turn. It never waits for a worker. A worker runs as its own pi session in a herdr pane, and a small shell script called the relay watches it. When something worth knowing happens, the relay files an event, and the event wakes the Orchestrator.

This page explains that loop from dispatch to completion. The full parameter reference for the tools is in [orch-dispatch.md](../pi-extensions/orch-dispatch.md). The rules for judging a worker's result are in the [house-rules skill](../framework/skills/house-rules/SKILL.md) (Evidence, Callbacks and reporting).

## The parts

```mermaid
flowchart LR
  O["Orchestrator<br/>(pi session)"] -- "orch_run or<br/>orch_dispatch" --> D["dispatch extension<br/>orch-dispatch.ts"]
  D -- "herdr tab create<br/>herdr agent start (--orch-result)<br/>herdr agent prompt" --> W["Worker<br/>(pi session in a herdr pane)"]
  D -- "writes and starts" --> R["Relay<br/>&lt;task&gt;-watch.sh"]
  W -- "orch_report writes" --> J[("result file<br/>&lt;report&gt;.result.json")]
  W -- "pi appends every message" --> S[("session file<br/>~/.pi/agent/sessions/...jsonl")]
  R -- "herdr agent get / wait" --> H["herdr"]
  H -. "knows the worker's state" .- W
  R -- "session-turn.mjs reads" --> J
  R -- "fallback if no result" --> S
  R -- "one JSON file per event" --> I[("relay inbox<br/>/tmp/orch/&lt;repo&gt;/relay-inbox/pending")]
  I -- "relay-inbox.ts sees the file" --> O
```

| Part | What it does | Where |
|---|---|---|
| `orch_run`, `orch_dispatch` | `orch_run` starts a package's executor and reviewers, and works out their names, briefs and report paths from the package's record. `orch_dispatch` starts every other role. Both do the same: open a tab, start the worker on the model its role is routed to with `--orch-result` and `--orch-kind`, arm the relay, submit the brief, and return. | `pi-extensions/orch-dispatch.ts` |
| Worker | A normal pi session that does the task, writes its report, and stops. | herdr pane named `<task>_<role>` |
| `orch-report.ts` | Loaded inside orchestrated workers only. When the worker stops, checks its report file and git, writes `<report>.result.json`, and tells the worker once if something is missing. Registers `orch_report` for verdicts, blocks and questions. | `pi-extensions/orch-report.ts` |
| Relay | A bash script with no model and no tokens. It watches one worker and files events. It never edits the board, retries, or stops the worker. | `/tmp/orch/<repo>/relay/<task>-watch.sh` |
| `session-turn.mjs` | Checks for a fresh `<report>.result.json`; if none (or `no_report`), reads the end of the worker's session file and saves its final message. | `pi-extensions/lib/session-turn.mjs` |
| Relay inbox | A folder of event files. An event written here survives even if the Orchestrator is not running yet. | `/tmp/orch/<repo>/relay-inbox/` |
| `relay-inbox.ts` | Runs inside the Orchestrator. It watches the inbox, moves each event to `processed/`, and delivers it: as the result of `orch_wait` when the Orchestrator is waiting, otherwise as a message that starts a turn. | `pi-extensions/relay-inbox.ts` |

## One dispatch, start to finish

```mermaid
sequenceDiagram
  autonumber
  participant O as Orchestrator
  participant D as orch_run / orch_dispatch
  participant W as Worker
  participant R as Relay
  participant I as Inbox

  O->>D: orch_run(package id) or orch_dispatch(role, agent, briefPath, reportPath, ...)
  D->>D: remove stale <report>.result.json
  D->>W: herdr agent start (model from routing, --orch-result, --orch-kind)
  D->>D: write <task>.armed, note armedAt, render relay
  D->>W: herdr agent prompt <brief>
  D->>R: start relay (detached)
  D-->>O: returns at once (agent, pane, relay paths)
  Note over O: the Orchestrator keeps working
  loop until something changes
    R->>R: herdr agent wait --until ... --timeout 20s
  end
  W->>W: tool calls, edits, tests, write report
  W->>W: commits and stops
  W->>W: orch-report.ts checks report and git, writes <report>.result.json (ready)
  R->>R: session-turn.mjs sees fresh result (mtime > armedAt)
  R->>I: settled event (report = reportPath, OUTCOME=ready)
  R->>R: exit
  I-->>O: RELAY_EVENT ... STATUS=settled ORCHESTRATOR_ACTION=update-tsk-board
  O->>O: read the report, then call orch_run for the next step
```

The call returns as soon as the brief is submitted and the first state change is seen. The Orchestrator learns about completion only through the event in the last steps, the same way a background job reports back through a callback.

## How the relay decides a worker is done

A worker that stops is done, and `orch-report.ts` decides what that means. It writes `<report>.result.json` atomically (`{ kind, outcome, head_sha, reason, summary, by, at }`), by one of two ways:

- **The worker stops** (`by: "settle_hook"`). An implementation is `ready` when its report is written, its worktree is clean, and something is new since the last prompt. `head_sha` is read from git. A plan or decision is `done` when its report is written.
- **The worker calls `orch_report`** (`by: "orch_report"`), for what code cannot know: a review's verdict, `blocked`, `brief_rejected`, `insufficient`, `question`. The tool checks that the outcome is legal for `--orch-kind`, that the report file exists (except for `question` and the goldfish, whose findings are in the call), and that `reason` is filled when required. For a review's `pass` or `fail` it also runs the reviewer's own cases (`review_cases.py`) and refuses a verdict they do not bear out.

`ready` means "worth checking". The full handoff check (`check_report.py`) runs in `orch_run`, and a failure goes back to the same worker.

The relay checks for a result only while herdr says the worker is `idle` or `done`, using `session-turn.mjs`:

1. **Fresh terminal result (`mtime > armedAt`):** any outcome other than `question` or `no_report` (`ready`, `blocked`, `brief_rejected`, `pass`, `fail`, `insufficient`, `done`, `timeout`) emits `settled` (with `ARTIFACT_OR_REPORT=<reportPath>`, `OUTCOME=`, `RESULT=`, `SUMMARY=`) and the relay exits.
2. **Fresh `question` result:** emits `question` (with `QUESTION=`) and keeps watching while the Orchestrator answers with `orch_run` `message` (or `herdr agent prompt` for a worker without a package).
3. **No fresh result (or `no_report`):** checks the worker's pi session file for a newest assistant message whose `stopReason` is not `toolUse` (`stop`, `error`, `aborted`) written after `armedAt` (non-message entries are skipped). Saves it to `/tmp/orch/<repo>/relay/<task>-turns/<task>-turn-<id>.md`, emits `turn_ended`, and keeps watching.

Nothing parses model text for a marker: neither a report file nor a final message can settle a lane.

```mermaid
stateDiagram-v2
  [*] --> Watching: relay armed
  Watching --> Working: herdr says working
  Working --> Watching: idle / done
  Watching --> Settled: fresh result (terminal outcome)
  Watching --> Question: fresh result (question)
  Watching --> TurnEnded: stopped turn without a result (or no_report)
  Question --> Working: orchestrator answers via prompt
  TurnEnded --> Working: worker starts another turn
  Watching --> Blocked: herdr says blocked
  Blocked --> Watching: working / idle / done again
  Watching --> Gone: agent missing 3 reads in a row
  Settled --> [*]: settled event, exit
  Gone --> [*]: gone event, exit
```

## Events the Orchestrator receives

Each event arrives as one line, for example:

```text
RELAY_EVENT: TASK=T9-IMPL AGENT=t9_executor STATUS=settled WAIT_GET=idle ARTIFACT_OR_REPORT=/tmp/orch/<repo>/reports/T9.md TSK_ID=T9 ORCHESTRATOR_ACTION=update-tsk-board RELAY_LOG=... OUTCOME=ready RESULT='/tmp/orch/<repo>/reports/T9.md.result.json' SUMMARY='Implemented C1 and ran checks.'
```

| Status | When the relay files it | Relay afterwards | What the Orchestrator does |
|---|---|---|---|
| `settled` | A fresh result with a terminal outcome (`OUTCOME=`, `RESULT=`, `SUMMARY=`). | Exits | Reads the report, runs handoff/review checks, and updates the board. The event only starts that check. |
| `question` | Worker called `orch_report` with `outcome: "question"` (`QUESTION=`). | Keeps watching | Reads the question and answers with `orch_run` `message`, or with `herdr agent prompt` for a worker without a package; the worker resumes. |
| `turn_ended` | A turn end with no result, or after `orch-report.ts` recorded `no_report` (`OUTCOME=no_report\|none`, `EXCERPT=`). | Keeps watching | Reads the saved final message, then answers the worker or tells it what to finish. See the next section. |
| `provider_error` | herdr reports the worker as blocked. Once per blocked spell. | Keeps watching | Inspects the pane; usually a provider or quota problem. |
| `idle_no_delivery` | The worker has been idle for 180 s (`IDLE_GRACE_SECONDS`) and nothing was reported in that time, for example because the session file could not be read. | Keeps watching | Inspects the worker. The event is `MISSING=turn-end`: no result or turn end was reported. |
| `gone` | herdr no longer knows the agent, on 3 reads in a row. | Exits | Checks what the worker left behind before closing the lane. |

Only `settled` carries `ORCHESTRATOR_ACTION=update-tsk-board`. Every other status carries `inspect-agent`.

## When a worker stops with something missing

A worker may stop too early: no report, uncommitted files, nothing new since the last prompt, or a review without a verdict. `orch-report.ts` then tells it once exactly what is missing, and it goes on. If it stops again, the hook writes `outcome: "no_report"` with the same reason and lets the run end. That is also how a question asked in plain text reaches the Orchestrator: the work is not there, so the stop is not taken for finished.

A turn that ends while the worker's own `run_command` still runs is not a stop either. Nothing is judged, and the relay reports neither that turn nor the idle time. When the command ends, its watcher wakes the worker with a `RUN_EVENT`, and the work is judged at the next stop. The watcher also wakes it when the command is silent for too long or runs past its time limit, and again each time a look has bought it more time. A wake-up nobody answers for 10 minutes goes to the Orchestrator as `agent_unresponsive`, and the watcher stays until somebody knows that the command ended. If that wake-up has not come 10 minutes after the command ended, or the watcher itself is gone, the relay reports `idle_no_delivery`. A question or a block that the worker reports meanwhile reaches the Orchestrator at once; a review verdict is refused until the command has ended.

A provider error is not a stop: nothing is judged, and the relay reports `turn_ended` with `STOP=error`. After an abort pi does not run the hook at all, and the relay reports `STOP=aborted`.

```mermaid
sequenceDiagram
  participant W as Worker
  participant R as Relay
  participant O as Orchestrator

  W->>W: stops with uncommitted files
  W->>W: orch-report.ts names them once; worker still stops -> writes no_report
  R->>R: saves final message from session file
  R-->>O: turn_ended, OUTCOME=no_report, EXCERPT='Which schema should I use?'
  Note over R: keeps watching
  O->>O: read the saved final message
  O->>W: the answer, or what to finish
  W->>W: finishes, commits, stops -> writes ready
  R-->>O: settled, OUTCOME=ready
  R->>R: exit
```

Re-dispatching is never needed: the worker and its relay are still running.

## Waiting never hangs

`herdr agent wait` without a timeout can block forever. Every wait in this loop has an upper bound:

| Where | Bound | What happens when it is hit |
|---|---|---|
| Relay between checks | `herdr agent wait --timeout 20000` (`RELAY_WAIT_MS`) | The relay checks again, so with nothing happening it still looks every 20 s. |
| Relay, if herdr ignores its own timeout | killed after 30 s (`RELAY_WAIT_CAP_SECONDS`) | The relay checks again. |
| Every other herdr call the relay makes (`agent get`, prompts) | killed after 15 s (`RELAY_HERDR_CAP_SECONDS`) | The call counts as a failed read: unknown, never gone. |
| Relay, if herdr fails at once | sleeps 20 s (`RELAY_POLL_SECONDS`) | The relay cannot spin on a broken herdr. |
| Every command a worker start runs | 60 s default (`DEFAULT_EXEC_MS`) | The command is killed and reported as a failure, never as success. A timed-out `herdr agent get` means "unknown", never "gone": dispatch refuses to start, and `orch_stop` reports the agent as not stopped. |

## Compared with in-process subagents

Some agent harnesses run a subagent inside the parent's process. The parent calls a tool, the subagent works, and the tool call returns the subagent's final message as its result. A background subagent works the same way, except that the harness queues a notification for the parent when the subagent finishes.

This framework gets the same contract across process boundaries:

| In-process subagent | Here |
|---|---|
| The tool call starts the subagent | `orch_run` or `orch_dispatch` starts a pi session in a herdr pane |
| The final message is the result | The worker stops; its session writes `<report>.result.json`, with the final message as its summary |
| The harness notices the subagent finished | The relay notices the fresh result file (or a turn end without one) |
| A completion notification is queued for the parent | An event file in the relay inbox; `relay-inbox.ts` delivers it as a follow-up that starts a turn |
| The parent blocks until the subagent is done | `orch_wait` returns on the next event, on a message from the human, or when its check every 10 minutes finds something new about a worker that will not go on by itself |

The difference is that the worker can outlive the Orchestrator's session, and the Orchestrator can restart without losing an event. The inbox is on disk, and each event is moved to `processed/` before it is delivered, so it is delivered at most once.

## Tuning

These variables are read by the relay when it starts:

| Variable | Default | Meaning |
|---|---|---|
| `RELAY_WAIT_MS` | 20000 | `herdr agent wait` timeout between checks |
| `RELAY_WAIT_CAP_SECONDS` | wait timeout + 10 | When a wait that ignored its timeout is killed |
| `RELAY_HERDR_CAP_SECONDS` | 15 | When any other herdr call is killed |
| `RELAY_POLL_SECONDS` | 20 | Back-off after a wait that failed at once |
| `IDLE_GRACE_SECONDS` | 180 | Idle time before `idle_no_delivery` |
| `ORCH_EVENTS_DIR` | `/tmp/orch/<repo>/relay-inbox` | Where events are filed |

## Where to look when something seems wrong

| Question | Look at |
|---|---|
| What did the relay see? | `/tmp/orch/<repo>/relay/<task>-relay.log` |
| What did the worker say at the end of each turn? | `/tmp/orch/<repo>/relay/<task>-turns/` |
| Which events were filed and delivered? | `/tmp/orch/<repo>/relay-inbox/pending/` and `processed/` |
| Is the worker alive, and in what state? | `orch_status`, or `herdr agent get <agent>` |
