# How subagents work

The Orchestrator hands work to subagents (workers) and goes on with its own turn. It never waits for a worker. A worker runs as its own pi session in a herdr pane, and a small shell script called the relay watches it. When something worth knowing happens, the relay files an event, and the event wakes the Orchestrator.

This page explains that loop from dispatch to completion. The full parameter reference for the tools is in [orch-dispatch.md](../pi-extensions/orch-dispatch.md). The rules for judging a worker's result are in the [house-rules skill](../framework/skills/house-rules/SKILL.md) (Evidence, Callbacks and markers).

## The parts

```mermaid
flowchart LR
  O["Orchestrator<br/>(pi session)"] -- "orch_dispatch" --> D["dispatch extension<br/>orch-dispatch.ts"]
  D -- "herdr tab create<br/>herdr agent start<br/>herdr agent prompt" --> W["Worker<br/>(pi session in a herdr pane)"]
  D -- "writes and starts" --> R["Relay<br/>&lt;task&gt;-watch.sh"]
  W -- "pi appends every message" --> S[("session file<br/>~/.pi/agent/sessions/...jsonl")]
  R -- "herdr agent get / wait" --> H["herdr"]
  H -. "knows the worker's state" .- W
  R -- "session-turn.mjs reads" --> S
  R -- "one JSON file per event" --> I[("relay inbox<br/>/tmp/orch/&lt;repo&gt;/relay-inbox/pending")]
  I -- "relay-inbox.ts sees the file" --> O
```

| Part | What it does | Where |
|---|---|---|
| `orch_dispatch` | Opens a tab, starts the worker on the model its role is routed to, arms the relay, submits the brief, and returns. | `pi-extensions/orch-dispatch.ts` |
| Worker | A normal pi session that does the task and ends its turn with a final message. | herdr pane named `<task>_<role>` |
| Relay | A bash script with no model and no tokens. It watches one worker and files events. It never edits the board, retries, or stops the worker. | `/tmp/orch/<repo>/relay/<task>-watch.sh` |
| `session-turn.mjs` | Reads the end of the worker's session file and answers one question: has a new turn ended, and what did the worker say? | `pi-extensions/lib/session-turn.mjs` |
| Relay inbox | A folder of event files. An event written here survives even if the Orchestrator is not running yet. | `/tmp/orch/<repo>/relay-inbox/` |
| `relay-inbox.ts` | Runs inside the Orchestrator. It watches the inbox, moves each event to `processed/`, and delivers it as a message that starts a turn. | `pi-extensions/relay-inbox.ts` |

## One dispatch, start to finish

```mermaid
sequenceDiagram
  autonumber
  participant O as Orchestrator
  participant D as orch_dispatch
  participant W as Worker
  participant R as Relay
  participant I as Inbox

  O->>D: orch_dispatch(agent, package or brief + marker, reportPath, ...)
  D->>W: herdr agent start (model from routing)
  D->>D: write <task>.armed, note armedAt, render relay
  D->>W: herdr agent prompt <brief>
  D->>R: start relay (detached)
  D-->>O: returns at once (agent, pane, relay paths)
  Note over O: the Orchestrator keeps working
  loop until something changes
    R->>R: herdr agent wait --until ... --timeout 20s
  end
  W->>W: tool calls, edits, tests
  W->>W: final message: "IMPLEMENTATION_READY_FOR_REVIEW: T9 ..."
  R->>R: newest message is a stopped assistant turn
  R->>R: wait 2 s, look again: same message
  R->>R: save it to <task>-turns/<task>-turn-<id>.md
  R->>I: settled event (report = saved file)
  R->>R: exit
  I-->>O: RELAY_EVENT ... STATUS=settled ORCHESTRATOR_ACTION=update-tsk-board
  O->>O: read the report, check evidence, update the board
```

`orch_dispatch` returns as soon as the brief is submitted and the first state change is seen. The Orchestrator learns about completion only through the event in the last steps, the same way a background job reports back through a callback.

## How the relay decides a worker is done

A worker's final message is its report. pi writes every message to the session file whether or not the worker follows the brief. The relay reads that file instead of trusting the worker to write a report at the right path.

A turn has ended when the newest message in the session file passes three checks:

1. It comes from the assistant.
2. Its `stopReason` is not `toolUse`. A message that calls a tool means the turn is still going. `stop`, `error` and `aborted` all end a turn.
3. It was written after the relay was armed. A turn from before this dispatch never counts.

Entries that are not messages (model changes, compactions, custom entries) are skipped and never decide the answer.

The relay checks for a turn end only while herdr says the worker is idle or done, so a pause between tool calls is never mistaken for one. It acts on the first look.

The relay saves the final message to `/tmp/orch/<repo>/relay/<task>-turns/<task>-turn-<id>.md`, once per turn, and checks whether its first non-empty line starts with the dispatched marker. Markdown emphasis such as `**` before the marker is fine. A marker quoted further down ("should I write READY: T9 even though tests fail?") does not count:

- With the marker, the event is `settled`, the saved file is the report, and the relay exits.
- Without it, the event is `turn_ended` and the relay keeps watching.

The relay never reads a report file to settle. A file the worker writes at `reportPath` is just a file the Orchestrator can read; only a turn end settles the lane.

```mermaid
stateDiagram-v2
  [*] --> Watching: relay armed
  Watching --> Working: herdr says working
  Working --> Watching: idle / done
  Watching --> Settled: newest message is a stopped turn with the marker
  Watching --> TurnEnded: newest message is a stopped turn, no marker
  TurnEnded --> Working: worker starts another turn
  TurnEnded --> Settled: a newer turn ends with the marker
  TurnEnded --> TurnEnded: a newer turn ends without the marker
  Watching --> Blocked: herdr says blocked
  Blocked --> Watching: working / idle / done again
  Watching --> Gone: agent missing 3 reads in a row
  Settled --> [*]: settled event, exit
  Gone --> [*]: gone event, exit
```

## Events the Orchestrator receives

Each event arrives as one line, for example:

```text
RELAY_EVENT: TASK=T9-IMPL AGENT=t9_executor STATUS=turn_ended WAIT_GET=idle ARTIFACT_OR_REPORT=/tmp/orch/<repo>/relay/T9-IMPL-turns/T9-IMPL-turn-1934279a.md TSK_ID=T9 ORCHESTRATOR_ACTION=inspect-agent RELAY_LOG=... STOP=stop EXPECTED_MARKER='IMPLEMENTATION_READY_FOR_REVIEW: T9' NOT_FOUND EXCERPT='I need the staging URL before I can run the smoke test.'
```

| Status | When the relay files it | Relay afterwards | What the Orchestrator does |
|---|---|---|---|
| `settled` | A turn end whose final message starts with the marker. | Exits | Reads the report, checks baseline, scope and worker state, then updates the board. The event only starts that check. |
| `turn_ended` | A turn end without the marker. One event per turn, never repeated. | Keeps watching | Reads the saved final message, then answers the worker or tells it to finish with the marker. See the next section. |
| `provider_error` | herdr reports the worker as blocked. Once per blocked spell. | Keeps watching | Inspects the pane; usually a provider or quota problem. |
| `idle_no_delivery` | The worker has been idle for 180 s (`IDLE_GRACE_SECONDS`) and nothing was reported in that time, for example because the session file could not be read. | Keeps watching | Inspects the worker. The event is `MISSING=turn-end`: no turn end was reported. |
| `gone` | herdr no longer knows the agent, on 3 reads in a row. | Exits | Checks what the worker left behind before closing the lane. |

Only `settled` carries `ORCHESTRATOR_ACTION=update-tsk-board`. Every other status carries `inspect-agent`.

## When a worker forgets the marker

A lane often stalls because the worker finishes, ends its turn, and never writes the marker, or writes the report somewhere else. The relay captures the final message either way:

```mermaid
sequenceDiagram
  participant W as Worker
  participant R as Relay
  participant O as Orchestrator

  W->>W: ends turn: "Done, all tests pass." (no marker)
  R->>R: confirm turn end, save final message
  R-->>O: turn_ended, EXPECTED_MARKER='...' NOT_FOUND, EXCERPT='Done, all tests pass.'
  Note over R: keeps watching
  O->>O: read the saved final message
  alt work looks complete
    O->>W: herdr agent prompt "Reply with the line: IMPLEMENTATION_READY_FOR_REVIEW: T9 REPORT=..."
    W->>W: ends turn with the marker
    R-->>O: settled, report = this final message
    R->>R: exit
  else the worker asked something
    O->>W: herdr agent prompt "<the answer>"
    Note over W,R: the next turn end gets its own event
  end
```

The same path covers a worker who prints a slightly wrong marker, or one who stops to ask a question. Re-dispatching is never needed: the worker and its relay are still running.

## Waiting never hangs

`herdr agent wait` without a timeout can block forever. Every wait in this loop has an upper bound:

| Where | Bound | What happens when it is hit |
|---|---|---|
| Relay between checks | `herdr agent wait --timeout 20000` (`RELAY_WAIT_MS`) | The relay checks again, so with nothing happening it still looks every 20 s. |
| Relay, if herdr ignores its own timeout | killed after 30 s (`RELAY_WAIT_CAP_SECONDS`) | The relay checks again. |
| Every other herdr call the relay makes (`agent get`, prompts) | killed after 15 s (`RELAY_HERDR_CAP_SECONDS`) | The call counts as a failed read: unknown, never gone. |
| Relay, if herdr fails at once | sleeps 20 s (`RELAY_POLL_SECONDS`) | The relay cannot spin on a broken herdr. |
| Every command `orch_dispatch` runs | 60 s default (`DEFAULT_EXEC_MS`) | The command is killed and reported as a failure, never as success. A timed-out `herdr agent get` means "unknown", never "gone": dispatch refuses to start, and `orch_stop` reports the agent as not stopped. |

## Compared with in-process subagents

Some agent harnesses run a subagent inside the parent's process. The parent calls a tool, the subagent works, and the tool call returns the subagent's final message as its result. A background subagent works the same way, except that the harness queues a notification for the parent when the subagent finishes.

This framework gets the same contract across process boundaries:

| In-process subagent | Here |
|---|---|
| The tool call starts the subagent | `orch_dispatch` starts a pi session in a herdr pane |
| The final message is the result | The final message, read from the session file, is the report |
| The harness notices the subagent finished | The relay notices the turn ended |
| A completion notification is queued for the parent | An event file in the relay inbox; `relay-inbox.ts` delivers it as a follow-up that starts a turn |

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
