# `orch-dispatch.ts` — Orchestrator dispatch tools

One extension, nine tools (`orch_dispatch`, `orch_status`, `orch_stop`, `orch_sweep`,
`orch_check_handoff`, `orch_check_spec_refs`, `orch_merge_back`, `orch_check_review`, `orch_check_gates`), for starting a worker on the model
and skills its **role** is assigned, watching it, retiring it, keeping the workspace clean, and
checking, reviewing and merging a package.

Files that make up this extension:

```mermaid
graph TD
  E["orch-dispatch.ts<br/><i>the eight tools + the guards</i>"]
  E --> RS["lib/relay-script.mjs<br/>renders the relay script<br/>+ briefMismatch()"]
  E --> HY["lib/orch-hygiene.mjs<br/>naming, protected panes<br/>+ four-level sweep planner"]
  RS -.->|"the relay runs it each check"| ST["lib/session-turn.mjs<br/>turn end + final message<br/>from the worker's pi session"]
  E --> OH["lib/orch-home.mjs<br/><i>where lane state lives</i>"]
  E --> RI["lib/run-identity.mjs<br/>herdrBin / whoami / listAgents"]
  RS -.->|"the relay sources it at run time"| RL[".planning/orch/relay-lib.sh<br/><i>in the orchestrated repo</i>"]
  E -.->|"reads via python3"| RO[".planning/orch/roles/models.yaml<br/>.planning/orch/roles/routing_lookup.py<br/>.planning/orch/roles/resolve_skills.py"]
  RL -.->|"files / delivers"| IB["lib/orch-events.mjs<br/>relay inbox"]
  IB -.-> RIW["relay-inbox.ts<br/><i>delivers events to the Orchestrator</i>"]
  E --> RND["lib/run-store.mjs<br/>lib/run-relay.mjs<br/><i>run_command run folders</i>"]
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
session** to confirm what really happened. There is no default role and no fallback
provider: an unassigned role is an error.

It also collapses the rest of the hand-run dance: create the tab, refuse to clobber a
live agent, submit the brief, arm a watch-only relay that settles on the worker's marked final message, and
confirm the agent actually started a turn.

---

## Guard: Orchestrator-only

All four tools are **registered in every session but refuse to run outside the
Orchestrator**, because the Orchestrator is the sole control plane and a worker must
not dispatch workers.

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
`orch-something`). Anything else is refused with instructions to run `/name
orchestrator`.

The same pattern is reused by `lib/orch-events.mjs` and `lib/run-store.mjs`, and the
shell side mirrors it in `.planning/orch/relay-lib.sh`.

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
`.planning/orch/orch-home` pin file in the repo → `/tmp/orch/<basename(cwd)>`.
Per-consumer overrides still win over the shared root: `ORCH_RELAY_DIR`,
`ORCH_EVENTS_DIR`, `RUN_COMMAND_RUNS_DIR`.

Defined once in `lib/orch-home.mjs`; the shell side mirrors it in `relay-lib.sh`.
Paths are resolved **lazily, at call time** — never captured at module load — because
the extension host imports the module once but the right directory depends on the
session's cwd.

> This used to be hardcoded to `/tmp/legacy-decisions/...` — the project where
> the machinery was first built. See "History" at the end.

---

## Tool 1 — `orch_dispatch`

> Start a worker on its role's assigned model and arm a completion relay.

### Parameters

| Parameter | Required | Default | Description |
| --- | --- | --- | --- |
| `role` | ✅ | — | `planning` \| `implementation` \| `reviewer` \| `architect` \| `interlocutor` \| `deliberation` \| `research`. Selects the model. No default. |
| `agent` | ✅ | — | Unique agent name, `[a-z][a-z0-9_-]{0,31}`. |
| `package` | implementation, reviewer | — | Package id (`.planning/ledger/<id>.package.yaml`). The brief is built from it by `build_brief.py`, beside the report (`<report>.brief.md`, or `<report>.fix<N>.brief.md`), and the build picks the skills to attach and the delivery route (low, medium or high risk), which the output reports. A reviewer dispatch for a low-risk package is refused. For a review it also checks model families for HIGH risk and records the tree for `orch_check_review`. |
| `fixCycle` | — | — | Implementation only: fix cycle 1–3. Needs `findings`. |
| `findings` | — | — | Recorded findings path, for a fix cycle or a re-review. |
| `readback` | — | `false` | Reviewer only, high-risk route: the read-back of the plan before implementation. A high-risk implementation dispatch is refused until the plan check passes and the ledger's last `## Plan checked` section says `result: match`. |
| `briefPath` | other roles | — | Path to the brief file whose **contents** are submitted. Refused for implementation and reviewer, whose brief is built. |
| `reportPath` | ✅ | — | The report the relay waits for. Must sit under the repo, its `<repo>.worktrees` folder, or this lane's state folder; any other place (another project's lane under `/tmp/orch`) is refused. |
| `marker` | ✅ | — | Marker string that must appear in that report. |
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
  G -- yes --> R["routeFor, then build_brief.py (implementation, reviewer)<br/>or skillsFor (other roles)<br/>reads models.yaml, package file, role card"]
  R --> RQ{"routing + lookup<br/>files exist?"}
  RQ -- no --> GR2["THROW<br/>routing file not found"]
  RQ -- yes --> P{"assertProviderReady<br/>pi auth check --provider"}
  P -- not ready --> GR3["THROW<br/>no fallback, no substitution"]
  P -- ready --> B["resolve briefPath<br/>exists? ≤ 100000 bytes?"]
  B --> C{"briefMismatch()<br/>brief literally contains<br/>reportPath AND marker?"}
  C -- no --> GR4["REFUSE<br/><i>fix the brief or the arg</i><br/>P1 single-sourcing"]
  C -- yes --> W{"live watcher already<br/>on this relayTask?"}
  W -- yes --> GR5["REFUSE<br/><i>would mix two lanes</i>"]
  W -- no --> PA["pane given?<br/>else herdr tab create<br/>--cwd --label"]
  PA --> X{"agent name<br/>already exists?"}
  X -- yes --> GR6["REFUSE<br/><i>will not replace it</i>"]
  X -- no --> S["herdr agent start<br/>--kind pi --pane<br/>-- --model provider/model<br/>--thinking level --skill ..."]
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
brief .../T179.brief.md (4210 bytes); relay /tmp/orch/alpha/relay/T179-COMPILE-watch.sh; it settles when its final message starts with "SPECS_COMPILED", else the relay reports turn_ended
```

The marker is the worker's signal that it finished. If the worker ends its turn without it, nothing hangs: the relay reports `turn_ended` with `EXPECTED_MARKER=... NOT_FOUND`, the saved final message and an excerpt, and keeps watching. `orch_status` reads the real state either way, so the orchestrator can look at the report and decide whether to accept it, ask for the marker, or re-dispatch.

Two lines when all is well, so the orchestrator's context does not grow with every dispatch; the
skills, thinking level and the rest are in `details`. Warnings are appended only when something is off:

- `WARNING: prompt rejected: ...`, `WARNING: the worker did not reach idle before the prompt.`, and a note when the prompt was resubmitted once.

- `WARNING: the live session is NOT on the assigned model. Fix this before trusting
  any output.` (`modelConfirmed` false)
- `WARNING: no working/blocked/done state was observed; the brief may not have started
  a turn.` (`turnStarted` false)

`details` carries `provider`, `assignedModel`, `assignedThinking`, `sessionModel`,
`modelConfirmed`, `pane`, `tab`, `briefPath`, `reportPath`, `marker`, `relayScript`,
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
| `the orch_* tools are Orchestrator-only` | session name does not match the pattern |
| `agent name '...' must follow <task>_<role>` | `agent` does not follow `<task>_<role>` |
| `tabLabel ... must follow '<task> - <description>'` | `tabLabel` does not follow `<task> - <description>` |
| `routing file not found` / `routing lookup not found` / `skill resolver not found` | `.planning/orch/roles/` incomplete |
| `provider '<p>' is not ready` | `pi auth check` did not say `ready`. **No substitution is made.** |
| `brief not found` | bad `briefPath` |
| `brief is N bytes (limit 100000)` | prompt the agent with the path instead |
| `the brief ... does not literally contain reportPath ... and marker` | P1 single-sourcing check |
| `reportPath ... is outside this lane` | The report path is not under the repo, its worktrees or the lane's own state folder |
| `relayTask ... still has a live watcher` | pick a unique `relayTask` |
| `an agent named 'x' already exists` | stop it first, or pick another name |
| `could not confirm that no agent named 'x' exists` | herdr did not answer `agent get` (timeout or error); check herdr, then dispatch again |
| `give either pane ... or tabLabel` | neither supplied |
| `the loaded orch_dispatch predates the brief cross-check` | session predates the change: run `/reload` |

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
`relay_emit_event`), and `.planning/orch/relay-template.sh` is the starting point for a
new relay. The library derives the repo root from its own location and names no project.
This extension is loaded globally, not per repo, so the path convention in
`lib/orch-home.mjs` and its shell mirror in `relay-lib.sh` must stay in step.

### The turn end is the completion signal

A worker's **final message is its report**, the way a subagent's final
message is its result. The relay reads it out of the worker's own pi session file
(`agent_session.value` from herdr) with `lib/session-turn.mjs`, so completion no longer
depends on the worker remembering to write a file at an agreed path. pi always writes
the session file, so a turn end cannot be skipped or land in the wrong folder.

A turn has ended when the **newest message entry** is an assistant message whose
`stopReason` is not `toolUse` (`stop`, `error`, `aborted`), written after the relay was
armed. A pending tool call, a tool result, or an unanswered prompt is a turn in
progress; non-message entries (`custom`, `compaction`, `model_change`, …) never decide.
The relay acts on the first look: it checks only while herdr says idle or done. The final
message is saved to `<relay dir>/<relayTask>-turns/<relayTask>-turn-<entry id>.md`
and labelled:

- marker present → `settled` (the saved message is `ARTIFACT_OR_REPORT`), exit;
- marker absent → `turn_ended` with `EXPECTED_MARKER='<marker>' NOT_FOUND` and an
  excerpt, and the relay **keeps watching**: the worker asked something, stopped early,
  or wrote a different marker. Each later turn end earns its own event, never twice.

A report file is never read by the relay: only a turn end settles the lane.

```mermaid
stateDiagram-v2
  [*] --> Watching: armed, stamp written
  Watching --> Settled: turn end with marker
  Watching --> TurnEnded: turn end without marker
  Watching --> Gone: state gone, 3 confirmed reads
  Watching --> Blocked: state blocked
  Watching --> IdleNoDelivery: idle/done past IDLE_GRACE_SECONDS, nothing reported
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

A turn end settles only when the first non-empty line of the final message starts with
the marker. The worker's excerpt and the expected marker are single-quoted on the event
line, so text from the worker cannot pose as another field.

Each event is **written to the relay inbox first** (durable, survives the Orchestrator
not listening yet); only if that write fails does it fall back to the older text
prompt. Exactly one of the two paths runs, so an event is never delivered twice.

| Status | Meaning |
| --- | --- |
| `settled` | Final message starts with the marker. Earns a **board update**. |
| `turn_ended` | Turn ended without the marker. Carries the saved final message, `STOP=`, `EXPECTED_MARKER='…' NOT_FOUND` and an excerpt. Keeps watching. |
| `gone` | Agent left the herdr registry (3 confirmed reads). Asks only to be **looked at**. |
| `provider_error` | Agent is `blocked`; the in-agent provider-error hook makes it visible. |
| `idle_no_delivery` | Continuously idle/done past the grace period with no turn end reported (e.g. the session file was unreadable). Carries `MISSING=turn-end`. One event per gap. |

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
a relay was armed for it — the relay `script`/`task`/`alive`, plus
`lastTurn { file, status, savedAt, excerpt }`: the newest final message the relay saved
for that task (`file` under the relay's turns folder), `status` (`settled` when its first
non-empty line starts with the marker, else `turn_ended`, the same rule the relay uses),
`savedAt` (the file's ISO mtime), and `excerpt` (first 200 characters, whitespace
collapsed). `lastTurn` is `null` when no turn has been saved yet.

The text line reads `name: state=… model=… last turn=<status> at <savedAt>|none relay=…`.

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

## Tools 5 and 6 — `orch_check_handoff` and `orch_merge_back`

> Run the package checks that used to be prose in `deliver-task`.

Both take a package `id` and read `.planning/ledger/<id>.package.yaml`, which the Orchestrator
creates once with `ledger_update`. They run the helpers installed beside `start-agent.sh`
(`check_report.py`, `merge_package.py`) and relay their lines; the rules and their tests live
with the helpers.

| Tool | Parameter | Default | Description |
| --- | --- | --- | --- |
| `orch_check_handoff` | `reReview` | `false` | Also require an "Addressed findings" heading (a correction cycle). |
| `orch_merge_back` | `dryRun` | `false` | Check every precondition and say what would happen; change nothing. |

`orch_check_handoff` answers `ready` in one line, or lists only the checks that failed; the full list is in the result's `details`. The checks are: marker, head commit named in
the report, clean worktree, executor idle or gone, a claim per contract row, every cited spec
section existing and named in the report's Spec coverage section, only owned paths changed, no
secrets added. When it says ready, it records the branch head in `.planning/ledger/<id>.checks.json`,
then records CRAP and duplication deltas (`crapper` and `dryer` from PATH, base against branch
head) on every route. They measure shape, not correctness: the result is a note, never a failed
check, and it never moves the package to another route. Missing tools leave a "not measured" note.

`orch_check_gates` takes the package `id` and is the correctness floor for the fast track: it
checks what is staged in the main tree against `HEAD` with the package's rules (the battery passes
in the staged tree, no test weakened, each `regression_test` fails on `HEAD` and passes staged,
only owned paths, no secret) and records the result in `.planning/ledger/fast-track.checks.json`.
The guard allows the Orchestrator's `git commit` on the fast track only after a pass for exactly
the staged tree. CRAP and duplication are recorded there too, never gated. It refuses a package
that is not on the low-risk route, and a refactor package must also pass its baseline check. The
battery runs in a `git archive` export of the staged tree, so a battery that needs untracked or
ignored files (installed dependencies, build output) must set them up itself.

`orch_merge_back` replaces the merge worker. It refuses unless the ledger's last state is
`ACCEPTED` or `AWAITING_INTEGRATION` and a `## Merge authorized` section holds
`scope: <branch> -> <base>`. It also needs the checks' own record (`.planning/ledger/<id>.checks.json`) at the current branch head: a ready handoff check, and for medium and high risk work (from the package) a PASS review recorded by `orch_check_review` with `reviewFile`. Ledger prose does not count, and a new commit makes the records stale. It then checks the main tree is on the base and clean, that the delta
is owned, runs the checks, merges with `--no-ff --no-commit`, runs the checks again, and commits.
A conflict or a check that passed before and fails after aborts the merge. It never pushes,
resets, or deletes a branch. Changes under `.planning/` never count as a dirty tree.

`orch_check_spec_refs` takes no package id. It runs `check_spec_refs.py` over `.planning/specs` and
lists every cited file path and symbol that no longer exists, then writes the same result as a
Markdown file. It is the first, code-only layer of the drift check; run it when a batch of packages
reaches `INTEGRATED` or when the human asks, before dispatching the researcher with `check-drift`.

| Tool | Parameter | Default | Description |
| --- | --- | --- | --- |
| `orch_check_spec_refs` | `out` | `.planning/drift/<today>-refs.md` | Result file, relative to the repo. |

## Tool 7 — `orch_check_review`, and reviewer dispatch

A reviewer dispatch must pass `package` to `orch_dispatch`. Before starting the reviewer, dispatch
runs `check_family.py`: for a HIGH-risk package it refuses when the `reviewer` and
`implementation` routes in `models.yaml` share a `family` (or either lacks one). It then runs
`review_snapshot.py take`, recording `HEAD`, status and the hashes of the owned files (every file
for HIGH risk) under the relay directory as `<relayTask>.snapshot.json`.

| Parameter | Required | Description |
| --- | --- | --- |
| `id` | yes | Package id the review was dispatched with. |
| `relayTask` | yes | The review dispatch's relay task, which names the record. |

`orch_check_review` compares the tree with that record and answers unchanged, or lists what
moved. The reviewer no longer writes its own before-and-after proof.

---

## End-to-end

```mermaid
sequenceDiagram
  autonumber
  participant O as Orchestrator
  participant D as orch_dispatch
  participant H as herdr
  participant W as Worker pi
  participant R as Relay detached bash
  participant I as Relay inbox

  O->>D: role, agent, briefPath, reportPath, marker, relayTask
  D->>D: orchestratorOnly guard
  D->>D: routing_lookup.py → provider/model/thinking
  D->>D: pi auth check --provider
  D->>D: briefMismatch(brief, reportPath, marker)
  D->>H: tab create (or reuse pane)
  D->>H: agent start --model … --thinking …
  D->>D: write .armed stamp + watch.sh
  D->>R: spawn detached
  D->>H: agent wait --until idle
  D->>H: agent prompt <brief>
  D->>H: read session file → model + state
  D-->>O: dispatched … model ok / MISMATCH, turnStarted
  loop bounded herdr agent wait (≤ RELAY_WAIT_MS)
    R->>H: agent wait <worker> --until …
  end
  W->>W: end turn with final message (= report)
  R->>R: session-turn.mjs: turn end? save final message
  R->>I: file RELAY_EVENT (settled / turn_ended)
  I-->>O: deliver event
  O->>D: orch_status  (verify, don't trust)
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

Compile-time constants in `orch-dispatch.ts`:

| Constant | Value | Meaning |
| --- | --- | --- |
| `MAX_BRIEF_BYTES` | `100_000` | Larger briefs are refused; prompt with the path instead. |
| `DEFAULT_CONFIRM_MS` | `25_000` | Turn + model confirmation window. |
| `DEFAULT_STOP_MS` | `60_000` | Stop timeout. |
| `POLL_MS` | `1_500` | Stop polling interval. |
| `DEFAULT_EXEC_MS` | `60_000` | Timeout on every command the extension runs (herdr included). |
| `SESSION_SCAN_BYTES` | `262_144` | Head of the session file scanned for the model id. |
| `ORCHESTRATOR_NAME_RE` | `^orchestrator(-[a-z0-9]+)*$` | Who may use these tools. |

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
