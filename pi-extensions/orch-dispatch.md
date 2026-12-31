# `orch-dispatch.ts` — Orchestrator dispatch tools

One extension, seven tools (`bm_open`, `bm_next`, `orch_consult`, `orch_status`, `orch_stop`,
`orch_sweep`, `bm_check_specs`), for starting a worker on the model
and skills its **role** is assigned, watching it, retiring it, keeping the workspace clean, and
checking, reviewing and merging a package.

Files that make up this extension:

```mermaid
graph TD
  E["orch-dispatch.ts<br/><i>registers the tools, for the Orchestrator only</i>"]
  E --> WT["lib/worker-tools.ts<br/><i>orch_consult, orch_status, orch_stop</i>"]
  E --> SW["lib/sweep-tool.ts<br/><i>orch_sweep</i>"]
  E --> PT["lib/package-tools.ts<br/><i>bm_open, bm_next, bm_check_specs</i>"]
  E --> RI["lib/run-identity.mjs<br/>who this session is<br/>+ the refusal for other sessions"]
  WT --> LW["lib/launch-worker.ts<br/><i>starts one worker</i>"]
  PT --> LW
  PT --> PC["lib/package-commands.ts<br/><i>bm_next, and bm open and bm next</i>"]
  PT --> PL["lib/plan.ts<br/><i>bm_open: the plan as a form,<br/>and opening from it</i>"]
  PL --> PC
  LW --> MR["lib/model-route.ts<br/><i>which model, and does it answer</i>"]
  LW --> WB["lib/worker-brief.ts<br/><i>brief and skills</i>"]
  LW --> RF["lib/relay-files.ts<br/><i>writes and starts the relay</i>"]
  RF --> RS["lib/relay-script.mjs<br/>renders the relay script<br/>+ briefMismatch()"]
  PC --> OP["lib/open-package.ts<br/><i>judgments -> open package</i>"]
  PC --> RP["lib/run-package.ts<br/><i>carries out the open step</i>"]
  OP --> LA
  OP --> RQ["lib/request.ts<br/><i>saves what the human typed</i>"]
  OP --> CA["lib/caller.ts<br/><i>which commands the answers name</i>"]
  RP --> CA
  RP --> NS["lib/next-step.ts<br/>record -> the one open step"]
  RP --> LA["lib/lanes.ts<br/>worker names + what became of them"]
  WT --> LV["lib/live-workers.ts<br/><i>which workers are out there</i>"]
  W["orch-report.ts<br/><i>in the worker: judges its stop<br/>+ the orch_report tool</i>"] --> OR["lib/orch-report.mjs<br/>result path + reader"]
  SW --> HY["lib/orch-hygiene.mjs<br/>naming, protected panes<br/>+ four-level sweep planner"]
  RS -.->|"the relay runs it each check"| ST["lib/session-turn.mjs<br/>fresh result or turn end<br/>from the worker's pi session"]
  ST --> OR
  RF --> OH["lib/orch-home.mjs<br/><i>where lane state lives</i>"]
  RS -.->|"the relay sources it at run time"| RL[".planning/orch/relay-lib.sh<br/><i>in the orchestrated repo</i>"]
  MR -.->|"reads via python3"| RO[".planning/orch/roles/models.yaml<br/>.planning/orch/roles/routing_lookup.py"]
  WB -.->|"reads via python3"| SK[".planning/orch/roles/resolve_skills.py"]
  RL -.->|"files / delivers"| IB["lib/orch-events.mjs<br/>relay inbox"]
  IB -.-> RIW["relay-inbox.ts<br/><i>delivers events to the Orchestrator</i>"]
  LV --> RND["lib/run-store.mjs<br/>lib/run-relay.mjs<br/><i>run_command run folders</i>"]
```

**Co-location requirement.** `orch-dispatch.ts` and `./lib/` must travel together. A
copy of the `.ts` without its sibling `lib/` fails at import time. Never copy one
without the other.

---

## Why this exists

On **2026-10-01** the Orchestrator hand-typed `herdr agent start <name> --kind pi
--pane <pane>` seven times without pinning a model. Every one silently came up on pi's
**default** model instead of the routing assignment, and one was a reviewer running the
same model family as the executor it was judging.

> Remembering is not a control.

So the tool reads the routing file, verifies the provider is actually authenticated,
pins `--model` explicitly, and then **reads the chosen model back out of the live pi
session** to confirm what really happened. There is no default role: an unassigned
role is an error. The one backup is the reviewer's optional `reviewer_backup` in
models.yaml: when the reviewer model is not ready and the backup is assigned and
ready, dispatch starts the reviewer on the backup and says so in a line of its
reply. No other role has a backup.

It also collapses the rest of the hand-run dance: create the tab, refuse to clobber a
live agent, pass `--orch-result` and `--orch-kind` so the worker gets the `orch_report` tool,
submit the brief, arm a watch-only relay that settles when `<reportPath>.result.json` appears,
and confirm the agent actually started a turn.

---

## Guard: Orchestrator-only

All these tools, and `orch_wait` and `ledger_add` with them, are **registered only in the
Orchestrator's session**, because the Orchestrator is the sole control plane and a worker must
not dispatch workers. Other sessions do not see them, so they do not pay for their descriptions
with every model call. A session that gets the name later has the tools from its next prompt on.
A session that loses the name keeps them; the seven tools above then refuse every call, while
`orch_wait` and `ledger_add` do not check the name again.

Identity is resolved in two steps, first hit wins:

1. `pi.getSessionName()` — the pi session name.
2. `process.env.HERDR_PANE_ID` → `herdr agent list` → the name of the agent that owns
   this pane.

That name must match:

```regex
^orchestrator(-[a-z0-9]+)*$
```

One orchestrator per space, so `orchestrator`, `orchestrator-alpha` and
`orchestrator-beta` all pass, while `extensibility-orchestrator` does **not** (the
pattern is anchored: a substring test would match a worker named
`orch-something`). Anything else gets no tools; run `/name orchestrator` to get them.

Both the lookup and the pattern live in `lib/run-identity.mjs`, which every extension uses. The
shell side mirrors the pattern in `.planning/orch/relay-lib.sh`.

---

## Lane state: where non-repo files live

Relay scripts, the relay inbox and run folders are **per repo**, keyed by the repo
directory name, so two projects never share a `/tmp` namespace:

```text
/tmp/orch/<repo>/relay/                    relay scripts + .armed stamps + -relay.log
/tmp/orch/<repo>/relay-inbox/              pending/ and processed/ event files
/tmp/orch/<repo>/runs/run-command/         run_command run folders
```

Resolution order, highest first: `ORCH_HOME` → a one-line
`.planning/orch/orch-home` pin file in the repo → `/tmp/orch/<basename(cwd)>`. A worker in `<repo>.worktrees/<ID>`
uses the state of `<repo>`, so its events reach the Orchestrator's inbox.
Per-consumer overrides still win over the shared root: `ORCH_RELAY_DIR`,
`ORCH_EVENTS_DIR`, `RUN_COMMAND_RUNS_DIR`.

Defined once in `lib/orch-home.mjs`; `orch_consult` writes the inbox path into each relay script.
Paths are resolved **lazily, at call time** — never captured at module load — because
the extension host imports the module once but the right directory depends on the
session's cwd.

> This used to be hardcoded to `/tmp/legacy-decisions/...` — the project where
> the machinery was first built. See "History" at the end.

---

## Tool 1 — `orch_consult`

> Start a planning or decision worker on its role's assigned model and arm a completion relay.

A package's executor and reviewers are started by `bm_next` (below), through the same flow.

### Parameters

| Parameter | Required | Default | Description |
| --- | --- | --- | --- |
| `role` | ✅ | — | `planning` \| `architect` \| `interlocutor` \| `deliberation` \| `research`. Selects the model. No default. |
| `agent` | ✅ | — | Unique agent name, `[a-z][a-z0-9_-]{0,31}`. |
| `briefPath` | ✅ | — | Path to the brief file whose **contents** are submitted. |
| `reportPath` | ✅ | — | The report the worker writes; its `orch_report` result lands beside it at `<reportPath>.result.json`. Must sit under the repo, its `<repo>.worktrees` folder, or this lane's state folder; any other place (another project's lane under `/tmp/orch`) is refused. |
| `relayTask` | ✅ | — | Relay TASK name, e.g. `T9-B-R2-REVIEW`. Must be unique per dispatch. |
| `tskId` | — | `""` | Board task id carried in the `RELAY_EVENT`. |
| `pane` | — | — | Existing shell pane. Omit to create a tab. |
| `tabLabel` | — | — | Tab label when creating a tab. Required if `pane` is omitted. |
| `tabCwd` | — | session cwd | Working directory for the new tab. |
| `workspace` | — | this orchestrator's own workspace | Workspace for the new tab. |
| `confirmMs` | — | `25000` | Milliseconds to await turn + model confirmation. |
| `allowUnmatchedBrief` | — | `false` | Escape hatch for the brief cross-check. Only for a verified false refusal (e.g. a path written across lines). **Record the reason.** |

Give **either** `pane` **or** `tabLabel`.

### The flow

```mermaid
flowchart TD
  A["execute()"] --> G{"orchestratorOnly()<br/>name matches the orchestrator pattern?"}
  G -- no --> GR["REFUSE<br/><i>worker must not dispatch workers</i>"]
  G -- yes --> R["routeFor, then build_brief.py (bm_next)<br/>or skillsFor (orch_consult)<br/>reads models.yaml, package file, role card"]
  R --> RQ{"routing + lookup<br/>files exist?"}
  RQ -- no --> GR2["THROW<br/>routing file not found"]
  RQ -- yes --> P{"assertProviderReady<br/>pi auth check --provider"}
  P -- not ready --> GR3["THROW<br/>no substitution<br/><i>except reviewer_backup if assigned and ready</i>"]
  P -- ready --> B["resolve briefPath<br/>exists? ≤ 100000 bytes?"]
  B --> C{"briefMismatch()<br/>brief literally contains<br/>reportPath?"}
  C -- no --> GR4["REFUSE<br/><i>fix the brief or the arg</i><br/>P1 single-sourcing"]
  C -- yes --> W{"live watcher already<br/>on this relayTask?"}
  W -- yes --> GR5["REFUSE<br/><i>would mix two lanes</i>"]
  W -- no --> PA["pane given?<br/>else herdr tab create<br/>--cwd --label"]
  PA --> X{"agent name<br/>already exists?"}
  X -- yes --> GR6["REFUSE<br/><i>will not replace it</i>"]
  X -- no --> S["rm stale result; herdr agent start<br/>--kind pi --pane<br/>-- --model provider/model<br/>--orch-result --orch-kind --skill ..."]
  S --> ARM["<b>arm relay BEFORE submitting</b><br/>stamp .armed, write watch.sh, chmod 755"]
  ARM --> RD["waitReady()<br/>herdr agent wait --until idle"]
  RD --> SL["sleep 3 s<br/><i>a fresh agent answers idle while attaching</i>"]
  SL --> PR["herdr agent prompt agent brief"]
  PR --> SP["spawn relay DETACHED"]
  SP --> PT["pollTurn(confirmMs)<br/>state + model read from the<br/>live pi session file"]
  PT --> RT{"refused, or<br/>code 0 but never started?"}
  RT -- yes --> RETRY["retry once<br/>waitReady, sleep 2 s,<br/>prompt, pollTurn"]
  RT -- no --> CMP
  RETRY --> CMP["sameModel(session, assigned)<br/>ok / MISMATCH / unconfirmed"]
  CMP --> OUT["report<br/>+ WARNINGs"]
```

### Key ordering decisions

- **Arm before submit.** The arm time is what makes turns that end after it belong to
  this dispatch, so the relay must be armed before the brief goes in.
- **Sleep 3 s before the first prompt.** A freshly started pi agent reports `idle`
  while it is still attaching, and a prompt in that window is **silently dropped**
  (observed on every dispatch of the 2026-10-01 wave).
- **Retry exactly once, and never on a bare timeout.** Two ways a brief is lost were
  observed live:
  1. the prompt command is *refused* while the agent is still settling
     (`not ready` / `stalled` / `timeout`), or
  2. the command **succeeds** but no turn ever starts — the agent sits at an empty
     prompt, which silently produced an idle worker that *looked* dispatched.

  A bare timeout proves neither, so it is not retried.

### What it returns

A text block plus structured `details`:

```text
dispatched t179_architect role=architect model=opencode-go/glm-5.3-flash (ok) pane=wE:p7 tab=wE:t9 state=working
brief .../T179.brief.md (4210 bytes); relay /tmp/orch/alpha/relay/T179-COMPILE-watch.sh; it settles when the worker's result .../T179-report.md.result.json says it is finished, else the relay reports turn_ended
```

When the worker stops, its session checks the report file (and git, for an implementation) and writes `<reportPath>.result.json`; a verdict, a block or a question comes from its `orch_report` call. If the worker asks a `question`, the relay emits `STATUS=question` and keeps watching. If something is missing, `orch-report.ts` tells it once what and then writes `no_report`; the relay emits `turn_ended` with the saved final message, `OUTCOME=no_report` (or `none`), and an excerpt, and keeps watching. `orch_status` reads the real state and result either way.

Two lines when all is well, so the orchestrator's context does not grow with every dispatch; the
skills, thinking level and the rest are in `details`. When the reviewer runs on
`reviewer_backup`, one extra `note:` line names the primary model and why it was
refused; the dispatch line and details name the backup model that really runs.
Warnings are appended only when something is off:

- `WARNING: prompt rejected: ...`, `WARNING: the worker did not reach idle before the prompt.`, and a note when the prompt was resubmitted once.

- `WARNING: the live session is NOT on the assigned model. Fix this before trusting
  any output.` (`modelConfirmed` false)
- `WARNING: no working/blocked/done state was observed; the brief may not have started
  a turn.` (`turnStarted` false)

`details` carries `provider`, `assignedModel`, `assignedThinking`, `skills`, `route`, `sessionModel`,
`modelConfirmed`, `pane`, `tab`, `briefPath`, `reportPath`, `resultPath`, `kind`, `relayScript`,
`relayTask`, `promptAccepted`, `promptRetried`, `readyBeforePrompt`, `promptNote`,
`state`, `turnStarted`.

### Model comparison

`sameModel()` normalizes case and strips `. _ - /` before comparing **whole** ids.
pi writes some ids with punctuation swapped (`github-copilot/claude-sonnet-5.5` is
recorded as `claude-sonnet-5-5`), which produced a **false mismatch** on the first
dispatch under the new routing. Both directions matter: a false alarm teaches distrust
of valid work, and a comparison loose enough to hide a real substitution would defeat
the point of reading the model back at all. Never a prefix, never a substring.

### Refusals

| Refusal | Cause |
| --- | --- |
| `this tool is Orchestrator-only` | session name does not match the pattern |
| `agent name '...' must follow <task>_<role>` | `agent` does not follow `<task>_<role>` |
| `tabLabel ... must follow '<task> - <description>'` | `tabLabel` does not follow `<task> - <description>` |
| `routing file not found` / `routing lookup not found` / `skill resolver not found` | `.planning/orch/roles/` incomplete |
| `provider '<p>' is not ready` | The model did not answer as ready. **No substitution is made**, except the reviewer's assigned and ready `reviewer_backup`. Without a ready backup, nothing starts and the error names the model(s) and reason(s). |
| `role ... needs briefPath` | a role with a hand-written brief must name `briefPath` |
| `brief not found` | bad `briefPath` |
| `brief is N bytes (limit 100000)` | prompt the agent with the path instead |
| `the brief ... does not literally contain reportPath` | P1 single-sourcing check |
| `reportPath ... is outside this lane` | The report path is not under the repo, its worktrees or the lane's own state folder |
| `relayTask ... still has a live watcher` | pick a unique `relayTask` |
| `an agent named 'x' already exists` | stop it first, or pick another name |
| `could not confirm that no agent named 'x' exists` | herdr did not answer `agent get` (timeout or error); check herdr, then dispatch again |
| `give either pane ... or tabLabel` | neither supplied |
| `the loaded extension predates the brief cross-check` | session predates the change: run `/reload` |

---

## The relay it arms

The relay is a **plain watch-only bash script** — not a model, no tokens. It watches
ONE agent and reports a fact. It never edits the `tsk` board (each event carries `TSK_ID`
and `ORCHESTRATOR_ACTION=update-tsk-board`, and the Orchestrator applies the status change
after reading the report and judging the outcome), never judges an outcome, and never
re-submits the brief — re-arming a relay must never re-send the brief into the agent composer.

Relays are written fresh to `$ORCH_RELAY_DIR/<TASK>-watch.sh` (by default
`/tmp/orch/<repo>/relay/`), never derived from another relay, and never edited while
running because bash reads scripts incrementally. Shared relay helpers live in
`.planning/orch/relay-lib.sh` (`relay_log`, `relay_state`, `relay_is_gone`,
`relay_blocked_label`, `relay_target`, `relay_fire`, `relay_fire_status`, `relay_settle`,
`relay_emit_event`). The library derives the repo root from its own location and names no project.
The inbox path comes from the generated script, not from the library.

### The worker's result is the completion signal

Every orchestrated worker is started with `--orch-result <reportPath>.result.json` and
`--orch-kind <implementation|review|readback|other>`. Only in those sessions does
`orch-report.ts` (rules in `lib/orch-report.mjs`) do anything. When the worker stops,
`agent_before_settle` writes `<reportPath>.result.json` atomically: `ready` for an
implementation whose report is written and whose worktree is clean, `done` for another role
whose report is written. If something is missing it tells the worker once what, and at the next
stop writes `outcome: "no_report"` with that reason. Judgments come from the worker, through the
`orch_report` tool, and a review without one never counts as a pass. A provider error or an
abort is not a stop: nothing is written and the relay reports the turn end.

A turn that ends while the worker's own `run_command` still runs is not a stop: nothing is
written, and the relay reports neither the turn nor the idle time. The `RUN_EVENT` that ends the
wait is not a new prompt, so work done before it still counts.

While herdr says `idle` or `done`, the relay invokes `lib/session-turn.mjs`:

- fresh result (`mtime > armedAt`) with a terminal outcome (`ready`, `blocked`, `brief_rejected`,
  `pass`, `fail`, `insufficient`, `match`, `mismatch`, `done`) → `settled` (`ARTIFACT_OR_REPORT`
  is `reportPath`, extra carries `OUTCOME=`, `RESULT=`, `SUMMARY=`), exit;
- fresh result with `outcome: "question"` → `question` (`OUTCOME=question`, `RESULT=`,
  `QUESTION=`), and the relay **keeps watching** while the Orchestrator answers via
  `herdr agent prompt`;
- no fresh result (or `outcome: "no_report"`) with a newly ended assistant turn in the worker's
  pi session file (`stopReason != "toolUse"`, written after `armedAt`) → saves the final message
  to `<relay dir>/<relayTask>-turns/<relayTask>-turn-<entry id>.md` and emits `turn_ended` with
  `STOP=`, `OUTCOME=<no_report|none>`, `RESULT=`, and `EXCERPT=`, and the relay **keeps watching**.

Nothing parses model text for a marker: neither the report file nor a final message can settle a lane.

```mermaid
stateDiagram-v2
  [*] --> Watching: armed, stamp written
  Watching --> Settled: fresh result (terminal outcome)
  Watching --> Question: fresh result (question)
  Watching --> TurnEnded: turn end without a result (or no_report)
  Watching --> Gone: state gone, 3 confirmed reads
  Watching --> Blocked: state blocked
  Watching --> IdleNoDelivery: idle/done past IDLE_GRACE_SECONDS, nothing reported
  Question --> Watching: event emitted
  TurnEnded --> Watching: event emitted
  Blocked --> Watching: state becomes working
  IdleNoDelivery --> Watching: state becomes working
  Settled --> [*]: event emitted, exit 0
  Gone --> [*]: event emitted, exit 0
```

### Waiting is bounded

Between checks the relay blocks in `herdr agent wait --until <states that would change
something>` instead of sleeping, so it reacts as soon as herdr sees a change. Every
wait carries `--timeout RELAY_WAIT_MS`: with nothing happening it still ticks every
20 s like the old poll, which is where gone detection and the idle watchdog run. A wait
that outlives `RELAY_WAIT_CAP_SECONDS` is killed, and a wait that fails for any reason
but its timeout backs off `RELAY_POLL_SECONDS`, so a hung or failing herdr can neither
stall the relay nor make it spin. The longest gap between two checks is about 30 s.
Every other herdr call the relay makes, including the `agent get` reads inside
`relay-lib.sh`, is killed after `RELAY_HERDR_CAP_SECONDS` (default 15) and counts as a
failed read.

Worker-supplied fields (`SUMMARY`, `QUESTION`, `EXCERPT`) and `RESULT` are single-quoted on the
event line, so text from the worker cannot pose as another field.

Each event is **written to the relay inbox first** (durable, survives the Orchestrator
not listening yet); only if that write fails does it fall back to the older text
prompt. Exactly one of the two paths runs, so an event is never delivered twice.

| Status | Meaning |
| --- | --- |
| `settled` | Fresh result with a terminal outcome (`OUTCOME=`, `RESULT=`, `SUMMARY=`). Earns a **board update**. |
| `question` | Worker called `orch_report` with `outcome: "question"` (`OUTCOME=question`, `RESULT=`, `QUESTION=`). Keeps watching. |
| `turn_ended` | Turn ended without a result, or after `settle_hook` wrote `no_report`. Carries the saved final message, `STOP=`, `OUTCOME=`, `RESULT=`, and `EXCERPT=`. Keeps watching. |
| `gone` | Agent left the herdr registry (3 confirmed reads). Asks only to be **looked at**. |
| `provider_error` | Agent is `blocked`; the in-agent provider-error hook makes it visible. |
| `idle_no_delivery` | Continuously idle/done past the grace period with no result or turn end reported (e.g. the session file was unreadable). Carries `MISSING=turn-end`. One event per gap. |

Tunables: `RELAY_WAIT_MS` (default 20000), `RELAY_WAIT_CAP_SECONDS` (default wait + 10),
`RELAY_HERDR_CAP_SECONDS` (default 15),
`RELAY_POLL_SECONDS` (back-off, default 20), `IDLE_GRACE_SECONDS` (default 180).

`ORCHESTRATOR_ACTION` is derived from the status and **never** from what the sender
wrote: only `settled` earns `update-tsk-board`; everything else is `inspect-agent`.

**The relay resolves its control plane at fire time, never from a hardcoded name.**
`relay_target` picks the single live agent matching `^orchestrator(-[a-z0-9]+)*$` whose
`cwd` is the relay's own repo. `ORCH_TARGET` pins it explicitly; an unresolvable or
ambiguous target **fails closed** rather than firing at a guess. The watched agent is
deliberately *not* used to find the workspace: relays fire after the worker has
settled, and a settled worker is often already gone from the registry.

---

## Tool 2 — `orch_status`

> Read workers' live state, model, relay status, and the last turn each one ended.

| Parameter | Required | Description |
| --- | --- | --- |
| `agents` | ✅ | Agent names to inspect. |

Nothing is cached: state and model come from Herdr and from each agent's own pi
session file. Per agent it reports `exists` (`true`, `false`, or `"unknown"` with a
`lookupError` when herdr did not answer), `state`, `pane`, `cwd`, `model`, and — if
a relay was armed for it — the relay `script`/`task`/`alive`, `result` (the parsed
`<report>.result.json` object, or `null`), and `lastTurn { file, savedAt, excerpt }`:
the newest final message the relay saved for that task (`file` under the relay's turns
folder), `savedAt` (the file's ISO mtime), and `excerpt` (first 200 characters,
whitespace collapsed). `lastTurn` is `null` when no turn has been saved yet.

The text line reads `name: state=… model=… result=<outcome|none> last turn=<savedAt|none> relay=…`.

Use it instead of several `herdr agent get` calls. Treat `idle`/`done` as completion;
a relay event is only a **trigger to go and look**.

---

## Tool 3 — `orch_stop`

> Retire workers: send `/quit` through the pane, wait until the agent is actually
> GONE, close the pane (skipping labelled layout panes such as `tsk` or `Sidebar`),
> and close the tab once its last pane is gone.

| Parameter | Required | Default | Description |
| --- | --- | --- | --- |
| `agents` | ✅ | — | Agent names to retire. |
| `closePane` | — | `true` | Close the pane after the agent is gone (never closes labelled layout panes). |
| `closeTab` | — | `true` | Close the tab when closing the pane leaves it empty. |
| `timeoutMs` | — | `60000` | Milliseconds to wait for each agent to disappear. |

It **verifies disappearance instead of assuming the quit worked**: `/quit` via
`herdr pane run`, then poll `herdr agent get` every `1500 ms` until gone or timed out.
Only then is the pane closed (if unlabelled) and its tab closed if `herdr pane list` shows no pane left in it. herdr's `tab list` carries no panes, so panes always come from `pane list`; if that call fails the tab stays open.
Outcomes: `already gone`, `gone`, `STILL PRESENT after timeout`, `UNKNOWN, not stopped`
(herdr did not answer the first `agent get`), plus `paneClosed` /
`paneProtected` / `paneCloseError` and `tabClosed` / `tabId` / `tabCloseError`. Only herdr's own `agent_not_found` counts as
gone: a read that timed out or failed never does.

---

## Tool 4 — `orch_sweep`

> Run the four-level workspace hygiene sweep across this workspace and repository.

| Parameter | Required | Default | Description |
| --- | --- | --- | --- |
| `dryRun` | — | `false` | Report all four levels without killing relays, closing tabs, or pruning worktrees. |

Covers all four cleanup levels while staying strictly inside the current workspace and
leaving labelled human layout panes untouched:

1. **Stale relays:** kills live relay watchers whose watched agent is no longer in Herdr's registry (prevents false completion events). If `herdr agent list` does not answer, this level is skipped and the result says so: no answer is not proof that every agent is gone.
2. **Empty tabs:** closes empty tabs in the current workspace, excluding the Orchestrator's own tab and any tab containing a labelled layout pane. A tab is empty when `herdr pane list` shows none of its panes. If `tab list` or `pane list` does not answer, or the Orchestrator's own tab cannot be found, this level is skipped and the result says so.
3. **Untracked worktree files:** lists untracked files (such as stranded evidence reports) in linked worktrees so the Orchestrator can collect them explicitly before disposal; never deletes them.
4. **Prunable worktrees:** runs `git worktree prune` when linked worktree directories are already gone.

## Tool 5 — `bm_open`

> Write a plan as a form (`plan_file.py`). The first `bm_next` opens the package from it (`open_package.py`).

| Parameter | Description |
| --- | --- |
| `type` | `task`, `refactor` (adds a heading) or `correction` (filled in from the package it replaces). |
| `replaces` | For a correction only: the id of the open package it corrects. |

It takes the next free `T<n>`, writes `.planning/ledger/<id>.plan.md` and returns its text. The Orchestrator fills it in
with its edit or write tool; the guard allows that until the package is open. Then `bm_next` reads it. A plan with a gap,
a missing heading or a line it cannot read is refused with all its problems at once and what the guide says about those
sections, and the same text is not tried again while `checks.yaml` is the same too (`<id>.plan-refused.json`). The guide,
`.planning/orch/skills/deliver-task/templates/plan-guide.md`, is where the notes in the form come from too.
What can only mean one thing is not refused: words after a quote, `high` for `high-risk`, a check without its dash,
a changed first line (`<id>.plan-type.json` keeps what was asked). What could lower the risk or skip a check is refused: two answers to one question, a heading
that stands there twice or that may mean one bm acts on (`## Protected files`), a code block that is never closed.
Any other heading of the writer's own becomes a note. A refusal the repository caused, such as a base on no branch, may be tried again.
`<id>.package.yaml` is the fixed copy the work starts from. `bm open` takes the same judgments as JSON.

| Who | Fields |
| --- | --- |
| The plan gives | `objective`, `risk_answers`, `owned_paths`, `contract` (`claim`, `evidence`, `regression_test` for a bug fix), `specs` or `specs_none` |
| when needed | `checks` (beyond the repository's own), `refactor`, `tests_may_change`, `protected_paths`, `route`, `design`, `notes`, `skills` |
| Code fills in | `risk` (from the answers), `specs_none` where the repository has no specs, claim ids, `base` (the branch checked out in the main tree), `branch` (`pkg/<id>`), `report`, `checks` (the `commands` of `checks.yaml` that concern `owned_paths`, before those the Orchestrator adds; when neither names any, those of the package merged last), and the `READY` ledger section with route, commit and time |

**The risk** comes from yes/no questions (`risk_answers.py`). The repository's own are the `questions` in `checks.yaml`, each with
the risk a yes gives; a file without `questions` gets the four shipped ones (`clock`, `same_moment`, `cannot_undo`, `access`).
The highest yes counts. Without one the risk is low when `exact_result` and `one_place` are both a yes, and medium otherwise.
A yes needs a quote from the task, which appears beside the route in the answer, the ledger and the briefs. For the two
simple questions the quote has to be in the human's messages or a cited spec, else the answer counts as a no in a plan, and the result says so; `bm open` refuses it. A missing answer is
refused with the full question. When `owned_paths` can reach a path that `checks.yaml`
marks with `use: touches` and `then: raise ...`, the package starts on that route. `route` asks for a stricter one; a
correction keeps at least the risk of the package it replaces.

Before it writes anything it tries the commands in an export of the base, which has no `.git`. A check that cannot
run at all is refused, also a `git` command that finds no repository there, and for a refactor so is any command
that fails, since old and new could not be compared. A check that only fails today is told in the answer.

`replaces: <id>` corrects an open package. What the new plan leaves as it was is copied, the new branch starts from the old
one's work, the old file stays as it is, and the old package is closed: `bm_next` and the merge refuse it.
The correction starts at least on the route the old package had reached, so own work that a check raised goes
on with a worker. The fix cycles the old package used count toward the correction's limit.
It also saves what the human typed in this session, word for word, in `.planning/ledger/<id>.request.json`
(`lib/request.ts`). `bm_next` does the same for a package file that a Planner wrote. The file is written once:
a later message does not change what the package was opened for. Messages from relays (`RELAY_EVENT:`) are left
out, and a correction keeps the words of the package it replaces. `build_brief.py` prints them above the contract
for the worker and the reviewer; past 12,000 characters it prints the newest and names the file for the rest.

Whether a package was replaced is read from the package files (`replaces`), so there is no second record.

## Tool 6 — `bm_next`

> Take a package from its package file to the merge, one call per stop.

| Parameter | Default | Description |
| --- | --- | --- |
| `id` | — | Package id. Opens the package from the plan first when that waits; else reads `.planning/ledger/<id>.package.yaml`, also one a Planner wrote. |
| `mergeApproval` | none | The human's own words that approve this merge. They are recorded in the ledger. Given early, they cover whatever the package becomes; given for an accepted package, they cover that commit only. When its code changes after that, only words passed once the new code is accepted count. |
| `message` | none | For the package's worker that asked something or stopped: the answer or instruction. |
| `self` | none | `true`: the Orchestrator does this low-risk work itself. `false`: hand work it started to a worker. |
| `shown` | none | Hands in the Orchestrator's own work: how each contract id and spec reference was shown, and an open `doubt`. |

```mermaid
flowchart LR
  B["read-back<br/>(high risk)"] --> E[executor] --> H[handoff check]
  H -->|fails: back to the executor, twice at most| E
  H --> R{route}
  R -->|medium, high| V[review] -->|PASS| A[ACCEPTED]
  R -->|low risk| A
  V -->|FAIL: fix cycle, up to the route's limit| E
  A --> P{human approved?}
  P -->|yes| M[merge] --> I[INTEGRATED]
  P -->|no| W[AWAITING_INTEGRATION]
```

Each call reads the package's record, asks `lib/next-step.ts` for the one step that is open, does it, and
goes on until a worker is busy or someone has to decide. The caller never supplies a cycle number, a
findings path, a report path or a worker name: they come from the record. Calling it again repeats
nothing that is done, so it is also how a new session picks a package up.

| Outcome | What happened |
| --- | --- |
| `started` | A worker was started. Wait for its report. |
| `waiting` | A worker is still open. Nothing was changed, except that a given `message` was passed on. |
| `own_work` | The Orchestrator does the work; the text names the folder, or says what to put right before handing in again. |
| `question` | A worker asks something. Answer with `message`. |
| `handoff_returned` | The handoff check failed and went back to the executor. |
| `handoff_failed` | It failed and cannot go back: the executor is gone, or it already went back twice. |
| `review_failed` | The verdict is FAIL. Read the findings; the next call starts the fix cycle. |
| `review_void` | The review does not count. The next call starts a fresh one. |
| `needs_approval` | Accepted, and waiting for the human. |
| `merge_failed` | The merge was refused or undone; the text says why. After a conflict or a check that fails on both sides together, the base is merged into the worktree and the executor is told, twice at most; when it is gone, a new one starts (`started`). |
| `integrated` | Merged and recorded. |
| `blocked` | A decision is needed; the text says which. |

**The record.** The ledger holds the states, the fix cycles (`commit:` and `findings:` lines) and the approval.
`<id>.checks.json` holds what the checks said, and at which commit. `<id>.lanes.json` holds the last worker of
each kind: read-back, implementation, review. All sit in `.planning/ledger/`, and the guard refuses the
Orchestrator's hand edits of them; workers are only told not to. A worker's result counts only when it is newer than its start or its last message.

**Own work** (`own_work.py`) takes the same path as a worker's. `self: true` prepares the same worktree and
branch and records the Orchestrator as the implementation in `<id>.lanes.json`, with the folder. While that
entry is open, the guard allows edits in that folder and nowhere else. `shown` commits the work as one commit,
made anew on every hand-in so nothing a check refused stays in the history, and writes the report and the
result file. The handoff check then runs the package's `checks`, as it does for a worker. They run in a
`git archive` export, so checks that need untracked or ignored files (installed dependencies, build output)
must set them up themselves. On a merge conflict the base is merged into the folder, markers included.

**Workers** are named `<id>_executor`, `<id>_review`, `<id>_readback`, with a number from the second one on. A review goes to
`<report>-review<n>.md`. A worker that vanished without a result is replaced.

**The report in a fix cycle** (`lib/earlier-report.ts`). The fixing worker writes only about its fix. When it starts, the
report from before is moved to `<report>-before-fix<n>.md`. When it hands in, that text is put back under the new one,
so the handoff check and the reviewer find every claim answered in one file.

**The handoff check** (`check_report.py`) first asks whether the work is finished, and that part is fixed: a `ready` result (`<report>.result.json`), its `head_sha` matching the branch head, clean worktree, executor idle or gone.

Then it checks the change itself, with the checks listed in `.planning/orch/roles/checks.yaml`. As shipped: a claim per contract row, every cited spec section existing and named in the report's Spec coverage section, no test weakened, each `regression_test` failing before and passing after, a refactor's baseline, only owned paths changed, no secrets added, and for low-risk work the program changed in one file at most, apart from tests and notes (`one-file`, which raises to medium risk).

The list is the human's: delete a line to turn a check off, or change its `then`, which says what a finding leads to:

- `refuse`: the change goes back to the worker.
- `raise medium-risk` or `raise high-risk`: the change goes on, on at least that route, so `bm_next` starts a reviewer next. A raise is saved in `<id>.checks.json` and never taken back, and the reviewer's brief says what caused it. A raise to high risk brings the full review by another model family. The plan read-back is skipped, because the code already exists. For `use: touches` the same raise is made when the package is opened, if it may change those paths, and then the read-back does come first.
- `note`: the finding is printed and shown to the reviewer.

Two kinds of line can be added. `use: touches` with `paths` finds changed files under those paths. `run: <command>` is the human's own check: it runs in a copy of the finished code, gets the change as JSON on stdin, and exits 0 for nothing found or 1 with one finding per printed line. Its files live in `.planning/checks/`, and the main tree's version of that folder is the one that runs. Before a worker starts, `bm_next` refuses a list with a mistake in it or with a program that is not there.

The guard refuses edits to the list and to `.planning/checks/` by any role, and the list is read from the main tree, so a branch cannot loosen it. Every run names the checks that are off. A mistake in the list, or a refusing check that cannot run, stops the run with an error instead of a pass. Without the file every check is on. The merge does not read the list: it still refuses a delta outside the owned paths and still runs the battery.

When it says ready, it records the branch head in `.planning/ledger/<id>.checks.json`.
It then records CRAP and duplication deltas (`crapper` and `dryer` from PATH, base against branch
head) on every route. They measure shape, not correctness: the result is a note, never a failed
check and never moves the package to another route, unless the list says so for `metrics`. Missing tools leave a "not measured" note.

The rules stay in the helpers installed in `.planning/orch/roles/`:

- **Review** (`review_snapshot.py`, `review_cases.py`, `record_review.py`): the tree is compared with the record
  taken at dispatch, and only an unchanged tree lets the verdict count. The reviewer hands in its own cases with
  `orch_report`; they run in a clean copy of the branch, there and again before the verdict is recorded. A PASS
  needs a case for every contract row and no failing case; a FAIL needs a failing one; every case quotes the
  request, the contract or a cited spec section word for word. A case that failed is kept in
  `<id>.checks.json` and runs again in every later review of the package.
- **Merge** (`merge_package.py`): needs the acceptance, the approval and the check records, a clean main
  tree on the base, and a delta inside the owned paths. It runs the checks, merges with
  `--no-ff --no-commit`, runs them again, and commits. A conflict or a check that passed before and
  fails after aborts the merge. It never pushes, resets, or deletes a branch. Changes under
  `.planning/` never count as a dirty tree. Preparing an Executor's worktree also adds
  `__pycache__/` to the repo's `info/exclude`, so Python's cache folders do not either.
  A merge that is stopped halfway undoes itself. One that is killed is undone by the next merge,
  unless something else changed in the main tree since; then it says so and changes nothing. An
  approval that a later ledger section supersedes does not count.

## Tool 7 — `bm_check_specs`

`bm_check_specs` takes no package id. It runs `check_spec_refs.py` over `.planning/specs` and
`docs/SPEC.md`, lists every cited file path and symbol that no longer exists, then writes the same result as a
Markdown file. It is the first, code-only layer of the drift check; run it when a batch of packages
reaches `INTEGRATED` or when the human asks, before dispatching the researcher with `check-drift`.

| Tool | Parameter | Default | Description |
| --- | --- | --- | --- |
| `bm_check_specs` | `out` | `.planning/drift/<today>-refs.md` | Result file, relative to the repo. |

## Reviewer dispatch

Before `bm_next` starts a reviewer, it
runs `check_family.py`: for a HIGH-risk package it refuses when the `reviewer` and
`implementation` routes in `models.yaml` share a `family` (or either lacks one). It then runs
`review_snapshot.py take`, recording `HEAD`, status and the hashes of the owned files (every file
for HIGH risk) under the relay directory as `<relayTask>.snapshot.json`. When the package has its own worktree,
merging another package into the main tree meanwhile is not a change.

The reviewer no longer writes its own before-and-after proof.

---

## End-to-end

```mermaid
sequenceDiagram
  autonumber
  participant O as Orchestrator
  participant D as bm_next / orch_consult
  participant H as herdr
  participant W as Worker pi
  participant R as Relay detached bash
  participant I as Relay inbox

  O->>D: package id, or role, agent, briefPath, reportPath, relayTask
  D->>D: orchestratorOnly guard
  D->>D: routing_lookup.py → provider/model/thinking
  D->>D: build_brief.py → brief (bm_next only)
  D->>D: briefMismatch(brief, reportPath)
  D->>D: pi auth check --provider
  D->>H: tab create (or reuse pane)
  D->>D: remove stale <reportPath>.result.json
  D->>H: agent start --model … --orch-result … --orch-kind …
  D->>D: write .armed stamp + watch.sh
  D->>H: agent wait --until idle
  D->>H: agent prompt <brief>
  D->>R: spawn detached
  D->>H: read session file → model + state
  D-->>O: dispatched … model ok / MISMATCH, turnStarted
  loop bounded herdr agent wait (≤ RELAY_WAIT_MS)
    R->>H: agent wait <worker> --until …
  end
  W->>W: write report, call orch_report → <reportPath>.result.json
  R->>R: session-turn.mjs: fresh result? (or save turn end)
  R->>I: file RELAY_EVENT (settled / question / turn_ended)
  I-->>O: deliver event
  O->>D: read the report, then bm_next (or orch_status to look)
  O->>D: orch_stop    (retire)
```

---

## Configuration reference

| Knob | Default | Effect |
| --- | --- | --- |
| `ORCH_HOME` | `/tmp/orch/<repo>` | Whole lane-state root. |
| `ORCH_RELAY_DIR` | `$ORCH_HOME/relay` | Relay scripts + stamps + logs. |
| `ORCH_EVENTS_DIR` | `$ORCH_HOME/relay-inbox` | Relay inbox root. |
| `RUN_COMMAND_RUNS_DIR` | `$ORCH_HOME/runs/run-command` | run_command run folders. |
| `RELAY_WAIT_MS` | `20000` | herdr wait timeout: the relay's idle tick. |
| `RELAY_WAIT_CAP_SECONDS` | wait + 10 | Hard cap: a herdr wait older than this is killed. |
| `RELAY_HERDR_CAP_SECONDS` | `15` | Hard cap on every other herdr call the relay makes. |
| `RELAY_POLL_SECONDS` | `20` | Back-off after a failed wait; tick while the agent is gone. |
| `IDLE_GRACE_SECONDS` | `180` | Idle-without-delivery grace period. |
| `ORCH_TARGET` | *discovered* | Pin the control-plane agent to wake. |
| `.planning/orch/orch-home` | — | One-line pin file naming this repo's state root. |

Compile-time constants:

| Constant | Where (`lib/`) | Value | Meaning |
| --- | --- | --- | --- |
| `MAX_BRIEF_BYTES` | `worker-brief.ts` | `100_000` | Larger briefs are refused; prompt with the path instead. |
| `DEFAULT_CONFIRM_MS` | `launch-worker.ts` | `25_000` | Turn + model confirmation window. |
| `DEFAULT_STOP_MS` | `worker-tools.ts` | `60_000` | Stop timeout. |
| `POLL_MS` | `commands.ts` | `1_500` | Stop polling interval. |
| `DEFAULT_EXEC_MS` | `live-workers.ts` | `60_000` | Timeout on every command the extension runs (herdr included). |
| `SESSION_SCAN_BYTES` | `model-route.ts` | `262_144` | Head of the session file scanned for the model id. |

---

## History

The three state paths were hardcoded to `/tmp/legacy-decisions/{relay,
relay-inbox,runs/run-command}` — the project where the machinery was first built. Any
other repo running an orchestrator inherited them, so two projects shared a `/tmp`
namespace, and `.planning/orch/relay-lib.sh` (a per-repo copy) hardcoded both the gamma
repo root and the bare agent name `orchestrator` in `relay_fire` / `relay_fire_status`.

The visible symptom: a relay armed in the `alpha` workspace fired its settle event
at the **gamma** control plane. Making the target *data* instead of a literal — resolved
from the live registry by name pattern **and** cwd — is what fixed it.

The same audit found alpha's `relay-lib.sh` copy was **stale** as well as
hardcoded: `lib/relay-script.mjs` calls `relay_is_gone`, `relay_blocked_label`,
`relay_fire_status` and `relay_emit_event`, and the copy defined none of them, so a
generated relay would have died on `command not found` even after the target was
corrected.

**Migrating a project that has state at a legacy path:** add a pin file or set
`ORCH_HOME` — the repo moves to `/tmp/orch/<repo>` otherwise. Nothing is deleted
either way: already-armed relays are self-contained scripts carrying their own
absolute paths, so they keep writing where they were armed.
