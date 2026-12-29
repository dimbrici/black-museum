# How it works

Start with the [README](../README.md) for the quickstart and four-ring overview, [layout](layout.md) for source-to-installed paths, and the [glossary](glossary.md) for definitions.
The [overview diagram](workflows-overview.svg) is a high-level guide, not the detailed operating policy.
The linked framework sources below own the rules, including qualifications that an overview cannot show.

## Roles before procedures

The [Orchestrator](../framework/roles/orchestrator.md) is the control plane: it classifies work, resolves dependencies, assigns workers, gathers evidence, and reports. The rules every role shares are in the [house-rules skill](../framework/skills/house-rules/SKILL.md).
It may do low-risk work itself, only in the folder that `orch_run` gives it. It does not do delegated work, change Git, or act on live systems.
It owns the ledger and local `tsk` board, rather than delegating their state changes to relays. Only its session has the `ledger_update` tool.

The [Planner](../framework/roles/planner.md) writes contracts for settled work; it does not design new behavior, judge results, or control workers.
The [Executor](../framework/roles/executor.md), named `implementation` in routing, is the only worker that edits code, within its contracted files and assignment.
It works in its own branch and worktree, commits only owned paths, and never merges its own work or pushes.
The [Independent Reviewer](../framework/roles/reviewer.md) checks one committed package read-only and writes its external review report.
It never repairs the work; disposable copies are permitted for authorized probes.
The reviewer uses a fresh context. For HIGH-risk work it is also a different model family from the Executor, never the same exact model.
The Orchestrator checks that separation at dispatch; it is not a worker's refusal decision.

The [Architect](../framework/roles/architect.md) owns specifications, decisions, and maintainability assessment, but does not edit code or dispatch agents.
The [Interlocutor](../framework/roles/interlocutor.md) discusses a major decision with the human.
The [Decision Maker](../framework/roles/deliberation.md) handles minor decisions: it proposes one decision per item, and the Architect's conformance check is the single check on it.
Those two roles share the `deliberation` assignment and have no human contact or canonical-write authority.
The [Researcher](../framework/roles/researcher.md) supplies one read-only evidence brief per requested item; it does not decide.
Decision-side pairs require fresh contexts, not different model families.
Their procedures are in the [`settle-question` skill](../framework/skills/settle-question/SKILL.md).

## Two workflow skills (three routes)

Unresolved product or architecture questions use the [`settle-question` skill](../framework/skills/settle-question/SKILL.md).
Settled requirements use the [`deliver-task` skill](../framework/skills/deliver-task/SKILL.md).
A large, one-time structural change without a feature trigger is an ordinary package with a `refactor` block ([`deliver-task`, refactor packages](../framework/skills/deliver-task/routes/refactor.md)): it names a metric that must improve, and the handoff check proves behaviour unchanged and the metric better by running the checks on the base and on the branch.
Refactoring needed by a feature stays within that feature's execution package.
After a batch of packages is integrated, a drift check compares the specs with the code: a script lists cited files and symbols that no longer exist, and the Researcher's [`check-drift` skill](../framework/skills/check-drift/SKILL.md) reports behaviour that no longer matches, one row per mismatch for the human to decide.
An unresolved design is a decision problem, not a reason to send work to a Planner.

### Decision: turn questions into settled requirements

Open questions enter the Question Pool.
The Architect records whether each item is major or minor; the human may promote any item to major.
Only the human may demote an item.

The human decides whether each item needs research. For researched items, Architect triage requires the human's recorded informed disposition of the evidence brief.
The Orchestrator presents the question, facts, uncertainties, options, and trust summary before requesting that disposition.
Research is offline by default, uses prior evidence first, and has one question, one brief, and one pass.
A needed code, cluster, container, or network experiment becomes a separately authorized execution package; the Researcher names it and stops.
New questions in research findings become pool items only through an Architect or human call.

The Interlocutor closes a major decision only after explicit human confirmation: approval, rejection with deferral, or an exact-text amendment.
The Architect checks every major and minor artifact for specification consistency, correct lane, and enough detail to integrate.
Claims that rely on research must trace to documented facts, reproducible output, or authorized external sources, not unlabelled model recall.
Architect dissent is recorded; the human prevails on a confirmed major decision.

The minor lane permits one proposal per item, not an open-ended debate.
Architectural conflict promotes to major; the Architect rules on non-architectural conflict with recorded reasons.
Minor items share one return budget across conformance conflict and batch denial; a denied item never receives a second return.
After that budget is consumed, architectural conflict promotes; a denied non-architectural item is terminal unless the human promotes it.
Re-entry after terminal denial requires a new pool item.

The human approves, denies, or exactly amends each minor item before the Architect integrates the approved batch scope.
The Architect orders batches by relevance, normally up to four items, with dependencies attached.
It rechecks coherence after vetoes; orphaned items move to a later batch with a ledger note.
An amendment that raises a new architectural question promotes the item to major.
The Architect alone integrates approved specifications and decision entries.
If the Architect is unavailable or stalled, decision work stops; another role cannot assume its judgments or writes.

### Execution: deliver a bounded change

A package is the smallest independently useful, testable, reviewable slice of settled work, not necessarily one file or checkpoint.
A known first consumer belongs with its helper when scope, authorization, dependencies, and reviewability permit.
Different permissions, ownership, security boundaries, objectives, or unresolved decisions can require a split.

Settled work runs on one of three delivery routes, named for the risk the delivery is run at, and picked at dispatch from the package's risk tier and whether it is one of several packages.
The risk tier comes from yes/no questions about the task, which are yours to change in `checks.yaml`. The four it starts with: does it involve the clock or dates, can two things use the same data at once (medium), can it do something that undoing the code does not bring back, does it change access or keys (high).
A task that gets no yes is medium risk, unless it is shown to be simple: it states the exact result it wants, and it changes what the program does in one function or command. Code looks at the finished change once more, and brings in a reviewer when low-risk work changed the program in more than one file.
A package that may change a path you marked as sensitive in `checks.yaml` starts at least on the route you gave that path.
Low risk: no plan. One worker or the Orchestrator does it straight from the human's words, tests plus the repository checks are the proof, and the Orchestrator accepts it on that report without a reviewer.
Medium risk: one fresh reviewer tries to break the change against the human's words and the contract, and answers with findings that each carry a failing test, or OK; one fix at most, then a recheck of that fix alone.
High risk (risk tier HIGH, several packages, or raised by the human) follows the steps below, and starts with a plan check: code makes sure that the paths and commands the package names exist, before any code is written, and a goldfish, a fresh reader with about three minutes, looks for cases where the plan gives a wrong result or no answer. It has one round and cannot reject the plan.
The route is never below the risk tier.

A Planner is required only when the work must be split into multiple acceptance packages.
Otherwise, the Orchestrator opens the package itself with `orch_open`, which fills in every fact code can know, and may still call a Planner when the contract is hard to get right.
Small effort never overrides the Planner trigger.
Nobody hand-writes a worker brief: `orch_run` builds each implementation and review brief from the package file and the short worker texts in [`deliver-task/fragments/`](../framework/skills/deliver-task/fragments/), so the worker never reads the whole delivery skill.
A plan is short: the files, the shape of the code and the choices the request left open. The request itself goes along word for word, so no row repeats it.
A doubt that would change the code is settled by a quick throwaway script, not by a guess.
When the change calls something outside the program, one line says what happens when that call fails or the run stops halfway.
The Orchestrator checks Planner-authored package files without rewriting them; its own get a pre-dispatch self-check.
A direct package found deficient after that check goes to a Planner for a new package, not an in-place patch or correction cycle.
A Planner's specification doubt gets one clarification round with the Architect; a genuinely new decision returns to the Question Pool.

Before dispatch, the Orchestrator checks baseline, owned paths, authorization, acceptance requirements, and service readiness.
Each package file names the spec sections it implements, or says why there are none. Every report answers them in a Spec coverage section, and the handoff check refuses work whose report skips a cited section, on every route. On the medium- and high-risk routes the reviewer also reads those sections and blocks on a requirement the code misses or no contract row covers.
The Executor implements only its brief, records checks and assumptions, and reports its committed work.
An impossible or contradictory brief stops work; it is not permission to redesign.
The Orchestrator checks report completeness, commit existence, clean worktree, and worker state before review dispatch.
The Independent Reviewer tries to break the change. Each finding comes with a small test (a case) that fails because of it, and the sentence it breaks: from the human's request, the contract or a cited spec section. Code runs the cases in a clean copy of the branch and drops a finding that does not fail there. Finding nothing is a valid result.
A reliable verdict is `pass` or `fail`; inability to provide one is `insufficient` (reported via `orch_report`).
The Orchestrator can make one replacement review assignment within an existing route; a route change returns to the human.
That limit is an instruction. Code limits fix cycles and returned hand-ins, but not how often a vanished worker is replaced or a void review is started again.

A correctable same-scope failure may get one correction cycle.
A failure counts only with a failing case that quotes the sentence it breaks; any other concern is a note and cannot start a cycle.
A cycle uses a fresh implementation assignment, limited to recorded blocking findings and direct consequences. A fresh reviewer then checks only the fix, and code runs the cases that failed again.
The fix-cycle brief is the same built brief plus [a short fix fragment](../framework/skills/deliver-task/fragments/implementation-fix.md) that points at the recorded findings; it adds no instructions or scope.
Tests and invariants must not be weakened to obtain a passing result.
There is no fix cycle at low risk and one at medium and high. When the recheck fails too, the human decides.
No progress, disagreement, changed scope or design, new ambiguity, the cap, or an irreversible next step stops the loop and escalates.
The ledger records the stop reason.

A passing review accepted by the Orchestrator establishes acceptance, not integration into the shipping tree.
The human must authorize integration separately, or explicitly pre-authorize its exact scope in the recorded `auto` mode; otherwise approval remains `pending`. An approval of a finished package covers that commit; changed code needs a new one.
After acceptance, the Orchestrator runs merge-back with `orch_run` as the package's closing step, never as a new acceptance package.
The tool refuses without the recorded authorization, aborts on a conflict or a regression, and hands a conflict back to the package's executor instead of discarding changes.
Dependent work unlocks only after prerequisites are accepted and any prerequisite worktree changes are integrated.

### Refactoring: change structure, preserve behavior

Standalone refactoring reuses the execution roles, independent review, ledger, and one correction cycle.
Diagnosis names the problem, affected boundary, invariants, risk, and things not to change.
The simplicity gate may reject a speculative plan or one without measurable simplification.
The human must approve the standalone refactor's owned paths before any edit; selecting backlog work is not edit authorization.
The baseline includes the commit, unchanged status, validation results, and golden output for behavior not covered by tests.
Small behavior-preserving slices use the named refactoring skills and verification between changes.
Each slice passes the full validation battery from a clean checkout; one fresh review checks the whole refactor at the end, or each slice when the risk is HIGH.
A behavior-breaking slice returns to the known-good baseline through an authorized Git action, rather than being patched forward.
Acceptance requires unchanged behavior plus measurable simplification; merge-back still needs the execution workflow's authorization.

## Human gates and safety boundaries

The human must explicitly authorize the exact repository-edit scope before edits; standing bookkeeping and approved-batch exceptions are limited as described below.
For a package, `orch_run` prepares the branch and worktree and commits the Orchestrator's own work. The merge needs the human's recorded approval.
The human must separately authorize every other Git action and its exact scope.
The human must explicitly authorize reading a secret for that exact case; workers must not search for alternative credentials.
The human must give separate explicit approval for deployment; permission to edit files does not include deployment.
The human must separately approve live actions, including live-cluster mutations; repository authorization does not cover them.
The human must separately authorize network access; research network permission must be explicit in each brief and defaults to none.

Approving the workflow supplies standing authorization for Orchestrator ledger writes and Architect sole-writer bookkeeping.
It also covers batch-approved integration exactly as approved, only in the approved specification and decision scope, never implementation edits.
Those exceptions do not grant Git, secret, deployment, or live-action permission.

Before edits, workers inspect a non-secret baseline and preserve unexplained or pre-existing changes.
Each file has one writable owner.
Baseline drift, unexpected changes, requirement conflict, secret exposure, unauthorized actions, or unresolved ambiguity stop affected work.
Policy instructions are not a complete security sandbox; a tool's presence does not grant permission to use it.
Some of these rules are enforced, not only stated: [the worker guard](../pi-extensions/guard.ts) refuses an Executor's Git commands that move history or the working tree, and any dispatched worker's read of a secret file. It also refuses to start `pi` from a shell, because pi takes a word it does not know as a prompt and opens a paid session. It acts only on agents started with `--orch-role`, which `orch_run` and `orch_dispatch` pass, and on the Orchestrator, whether pi or herdr names it.
For configuration with live-cluster effects, policy additionally requires bounded offline proof of the exact artifact before deployment.

## The control loop and completion signals

The repeated control loop is: classify, check authority, assign, collect evidence, verify outcome, then accept, block, or escalate.
The framework enforces five inward-only rings (`portable < harness < roles < helpers < pi-extensions`) checked by [`check_scope.py`](../framework/helpers/check_scope.py).
[`orchdoc.ts`](../pi-extensions/orchdoc.ts) re-reads `orchestrator.md`, `house-rules/SKILL.md`, and its approval list into the Orchestrator's system prompt on every turn.
The routing [assignment file](../framework/roles/models.yaml) selects replaceable model-service data, not role authority or risk policy.
The [shared model lookup](../framework/helpers/routing_lookup.py) and [skill resolver](../framework/helpers/resolve_skills.py) supply model assignments and role-bound `--skill` paths to `orch_run` and `orch_dispatch`.
The [dispatch extension](../pi-extensions/orch-dispatch.ts) checks service availability, validates `<task>_<role>` and `<task> - <description>` names, passes explicit `--model` and `--skill` flags, and reads the actual session model back.
Invalid or unavailable assignments stop dispatch rather than silently selecting a fallback. The reviewer may use its optional assigned and ready `reviewer_backup` instead.
For HIGH-risk work, dispatch refuses a reviewer whose route has the Executor's model family (`family` in `models.yaml`), and it records the tree before every review so a later check can prove the reviewer changed nothing.

`orch_run` starts a package's workers and `orch_dispatch` the others (passing `--orch-result` and `--orch-kind` so the worker gets `orch_report`) and each arms a watch-only relay; `orch_status` reads live state, session model, the worker's result outcome, and the last turn it ended.
`orch_stop` requests retirement, checks disappearance before closing an unlabelled pane, and closes the tab once its last pane is gone.
`orch_sweep` runs the four-level workspace hygiene sweep: kills orphaned relays, closes empty task tabs in the current workspace (never labelled layout panes), lists untracked files in linked worktrees, and prunes gone worktrees.
An orchestrated worker is done when it stops. Its session (`pi-extensions/orch-report.ts`) then checks the report file (and git, for an implementation) and writes `<report>.result.json`. Only judgments come from the worker, with the `orch_report` tool: a verdict, a block, a question.
The generated relay settles when that fresh result file carries a terminal outcome, emits `question` when the worker asks for clarification, and otherwise saves the worker's final message and emits `turn_ended` while keeping watch.
[How subagents work](how-subagents-work.md) walks through the whole loop with diagrams.
Settlement is weaker than verified completion: the Orchestrator must inspect the full report, baseline, scope, authorization, and actual worker state.
Only verified `idle` or `done` supports completion; blocked, unknown, disappearance, silence, or a timeout does not.
A relay cannot approve work, update the board, retry the assignment, or kill its worker.

Structured outcomes (`ready` / `blocked` / `brief_rejected` for implementation, `pass` / `fail` / `insufficient` for review, `done` for the goldfish, `done` / `blocked` for other roles, plus `question` for any role) replace hand-typed text markers; `HANDOFF_FAILED` remains the Orchestrator's stop class for terminal inability to meet acceptance safely.
Orchestrated workers settle through the Orchestrator-owned relay with no manual callback; where a decision-side brief configures a direct callback instead, it prompts the registered Orchestrator without waiting.
Callback submission and `RELAY_EVENT` both trigger verification; neither establishes completion.
The [inbox implementation](../pi-extensions/lib/orch-events.mjs) retains event files, but claims them before live delivery.
A crash between claim and delivery can leave retained evidence without a live notification; delivery is not guaranteed.

For long local commands, `run_command` returns a run folder while a separate command watcher reports completion, stalls, crashes, or excessive duration.
It watches the command, not the worker; time alerts do not kill, retry, extend, or approve work.
The foreground watchdog reports open tool calls that are silent or too long; it also takes no corrective action.
These mechanisms are in [command handling](../pi-extensions/run-command.ts) and [the watchdog](../pi-extensions/tool-watchdog.ts).

## Records and advisory material

Consumer `.planning/specs/` holds living specifications; consumer `.planning/decisions/` holds append-only decisions and separately typed process records.
The Architect alone writes both; supersession adds a linked decision entry and rewrites the affected specification section.
Consumer `docs/SPEC.md` holds the few rules that every change must respect, each with an id. Code puts them in the briefs, and the reviewer checks them in the diff and in the unchanged code it calls. This repository's own rules are in [SPEC.md](SPEC.md).
Consumer `.planning/ledger/` records package and decision-item state under the Orchestrator's ownership; it never amends specifications or decisions.
Briefs define assignments, while reports collect evidence outside the decision log and consumer planning directory.
The default runtime-state root is `/tmp/orch/<repo>/`, with relay scripts, inbox, command runs, and adjacent reports.
`ORCH_HOME` can relocate that root; the [state resolver](../pi-extensions/lib/orch-home.mjs) defines the convention.
The Architect's proposed debt-register location is not an established record home.

The advisory [explore-feature skill](../framework/skills/explore-feature/SKILL.md) can prepare a pending report or a human-confirmed direction and unresolved candidates.
The Orchestrator document routes it: one fresh agent in the existing Interlocutor role holds the conversation as an interim arrangement, and the human types in that agent's pane.
It grants no implementation or canonical-write authority; human direction confirmation does not supply execution permission.
A script beside the skill checks the brief's entry gate: no direction is recommended while a claim that affects the choice is unverified.
For a Complex request, up to three fresh readers look at the draft through one lens each, and one reads it back, before the human sees it.
A confirmed brief is kept in the ledger with its Question Pool item, so its unverified claims travel with the work.
Generic exploration input and the per-item Researcher lane do not activate that separate conversation route.
For source ownership and installed-versus-consumer paths, see [layout](layout.md); definitions remain in the [glossary](glossary.md).
