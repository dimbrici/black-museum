# black-museum

Multi-agent coordination harness for [Pi](https://github.com/badlogic/pi-mono) and Herdr, shipped with the `bm` CLI (`@dimbrici/bm`).

It separates proposing, editing, reviewing, and approving across independent roles so no worker ever approves its own work. The architecture rests on one structural rule: four concentric rings (`portable < harness < roles < helpers`) where a file may depend only on its own ring or an inner one, role cards bind skills in YAML front matter resolved by code at launch, and a pre-commit check enforces zero outward references and zero cycles.

## Quickstart

Install the `bm` CLI from the latest GitHub Release. The install sets the machine up once: the framework in `~/.pi/agent/orch`, the pi extensions, [pi-meter](https://github.com/dimbrici/pi-meter) and the provider overrides in `~/.pi/agent/models.json`. Then point each repository at it:

```bash
npm i -g https://github.com/dimbrici/black-museum/releases/latest/download/bm.tgz

cd your-project
bm init          # links .planning/orch/ to the machine setup, seeds models.yaml and checks.yaml, updates .gitignore
bm check         # reports anything missing on the machine or in this repository
bm update        # refreshes the machine setup (run it if npm skipped install scripts)
bm upgrade       # upgrades the global `bm` CLI; the new version sets the machine up again
```

An agent that works without the Orchestrator, such as Claude Code, uses the same checks through three commands. Point it at [`.planning/orch/roles/client.md`](framework/roles/client.md), one page that says how:

```bash
bm open work.json --request request.md   # opens a package; code sets the risk
bm next T1                               # does every open step, then says what is needed
bm verdict T1 verdict.json               # the reviewer hands in its verdict and its tests
```

A bug that got through can be kept as a lesson, with its failing test, under `.planning/lessons/`. After a merge, bm saves each bug the review proved there by itself, and the `judge` model in `models.yaml` says whether it is a real problem that a better plan could have prevented:

```bash
bm lessons                     # what this repository has learned
bm lessons learn lesson.json   # adds one bug and its rule; client.md has the fields
```

One-off use without installing globally:

```bash
npx -y https://github.com/dimbrici/black-museum/releases/latest/download/bm.tgz init
```

After `bm init`, edit `.planning/orch/roles/models.yaml` with your provider/model assignments (keeping `implementation` and `reviewer` on different model families). `checks.yaml` beside it lists the checks that run on a finished change; delete a line to turn one off, or add your own. For version pinning, what the install sets up, and troubleshooting, see [docs/installation.md](docs/installation.md).

## How it fits together

```text
  portable skills  <──  harness skills  <──  role cards + models.yaml  <──  helpers (runtime)  <──  pi extensions
  (know nothing of      (roles by id,        (identity, authority,          (launch, resolve        (tools and hooks
   the harness)          ledger, briefs)      YAML skills: bindings)         skills, scope check)    inside pi)
```

Dependencies point strictly inward; [`check_scope.py`](framework/helpers/check_scope.py) verifies this graph on every commit; the rings are listed in the script itself.

| Layer | Location | What it owns |
| --- | --- | --- |
| **Skills** | `framework/skills/` | 10 on-demand `SKILL.md` procedures (7 portable engineering/review skills + 3 harness workflow skills) plus bundled templates and references. |
| **Role cards & models** | `framework/roles/` | 8 thin role cards declaring `role:` and `skills:` in YAML front matter, [`client.md`](framework/roles/client.md) for an agent that works without the Orchestrator, plus user-editable [`models.yaml`](framework/roles/models.yaml) and [`checks.yaml`](framework/roles/checks.yaml). |
| **Helpers** | `framework/helpers/` | Shell and Python scripts that resolve models ([`routing_lookup.py`](framework/helpers/routing_lookup.py)), resolve bound skills ([`resolve_skills.py`](framework/helpers/resolve_skills.py)), watch relays, and check ring boundaries ([`check_scope.py`](framework/helpers/check_scope.py)). |
| **Pi extensions** | `pi-extensions/` | Runtime hooks and control-plane tools: [`orchdoc.ts`](pi-extensions/orchdoc.ts) (injects Orchestrator rules every turn), [`orch-dispatch.ts`](pi-extensions/orch-dispatch.ts) (`bm_next`, `orch_consult`, `orch_status`, `orch_stop`, `orch_sweep`, package checks), [`orch-report.ts`](pi-extensions/orch-report.ts) (in-worker `orch_report` result tool), [`relay-inbox.ts`](pi-extensions/relay-inbox.ts) (delivers worker events, `orch_wait`), detached command runner, and watchdog. |

## The 10 skills

### Harness skills (`scope: harness`)

| Skill | Purpose |
| --- | --- |
| [`house-rules`](framework/skills/house-rules/SKILL.md) | Control-plane invariants: authorization gates, risk tiers, evidence, callbacks and reporting, ledger states, classification, and never blocking on the human. |
| [`settle-question`](framework/skills/settle-question/SKILL.md) | Decision workflow: question pool, human-gated Research lane, Major dialogue lane, Minor lane (one Decision Maker), Architect conformance check, and batch approval. |
| [`deliver-task`](framework/skills/deliver-task/SKILL.md) | Execution and standalone refactoring lifecycle (Plan, Start, Review, Fix, Finish, refactor packages, drift check), standing review criteria RC1–RC12, worker outcomes, and brief templates (`templates/`). |
| [`check-drift`](framework/skills/check-drift/SKILL.md) | The Researcher's read-only comparison of `.planning/specs` with the code: a dated drift report with one row per mismatch for the human to decide. |

### Portable skills (`scope: portable`)

| Skill | Purpose |
| --- | --- |
| [`code-factory`](framework/skills/code-factory/SKILL.md) | Core engineering loop (*Make it Work → Make it Right → Practice*) with design and complexity references (`LOCAL.md` holds repository authority overrides). |
| [`measure-code`](framework/skills/measure-code/SKILL.md) | Deterministic quality metrics (`crapper`, `dryer`, `mutator`), thresholds, and `.metrics/` snapshots. |
| [`review-structure`](framework/skills/review-structure/SKILL.md) | Structural review in three modes: **diff** (changes), **discover** (refactor candidates), and **boundaries** (layering and coupling). |
| [`refactor-code`](framework/skills/refactor-code/SKILL.md) | Behaviour-preserving refactoring loop with pre-flight checks and pattern catalogue. |
| [`sketch-design`](framework/skills/sketch-design/SKILL.md) | Component diagrams via external `uml-viewer` (map, what-if proposals, stub sketches, `.metrics/` overlay); holds `md_uml.py` and `ir_to_mermaid.py`. |
| [`explore-feature`](framework/skills/explore-feature/SKILL.md) | Advisory feature exploration that turns an open idea into a concise brief and decision candidates. |
| [`write-pr`](framework/skills/write-pr/SKILL.md) | Pull request authoring rules: story-first body, design choices with their price, a numbered change map, and a helper to publish and read back the body. |

## The 8 roles

| Side | Role card | Route id | Responsibility |
| --- | --- | --- | --- |
| Control plane | [`orchestrator.md`](framework/roles/orchestrator.md) | `control-plane` | Classifies work, checks authority, dispatches workers, verifies evidence, owns `.planning/ledger/` and the `tsk` board; never edits repo code. |
| Execution | [`planner.md`](framework/roles/planner.md) | `planning` | Partitions settled specs into reviewable packages and authors task/review briefs. |
| Execution | [`executor.md`](framework/roles/executor.md) | `implementation` | Only role that edits code, isolated in its own branch and worktree; never pushes or merges. |
| Execution | [`reviewer.md`](framework/roles/reviewer.md) | `reviewer` | Fresh, read-only review (a different model family from the Executor for HIGH-risk work); verdicts `pass`, `fail`, or `insufficient` via `orch_report`. |
| Decision | [`architect.md`](framework/roles/architect.md) | `architect` | Triages questions, checks conformance, stewards maintainability debt; sole writer of `.planning/specs/` and `.planning/decisions/`. |
| Decision | [`interlocutor.md`](framework/roles/interlocutor.md) | `interlocutor` | Holds Major-lane decision dialogues and pre-pool feature explorations directly with the human. |
| Decision | [`deliberation.md`](framework/roles/deliberation.md) | `deliberation` | Minor-lane Decision Maker (read-only, no human contact). |
| Decision | [`researcher.md`](framework/roles/researcher.md) | `research` | Read-only, offline-by-default investigation producing one bounded evidence brief per question. |

## Requirements

- **`bm` CLI**: Node.js `>= 22` and npm (no git checkout or git binary required for installed `update`, `init`, or `check`).
- **Running the automated orchestration loop**: Pi, Herdr, Git, Bash, Python 3 with PyYAML (for `routing_lookup.py`), and configured model providers in `models.yaml`.
- **Optional**: Local SearXNG service for `pi-extensions/web_search.ts` (offline coordination does not require it).
- **Optional**: [pi-meter](https://github.com/dimbrici/pi-meter) records what each pi session costs. `bm update` installs it unless you pass `--without meter` ([details](docs/installation.md#optional-pi-packages)).

## Documentation

| Document | Covers |
| --- | --- |
| [docs/how-it-works.md](docs/how-it-works.md) | End-to-end roles, workflow routes, human authorization gates, and the control loop. |
| [docs/workflows-overview.svg](docs/workflows-overview.svg) | Visual map of control plane, gates, workflows, roles, and relays (source: [`.reladraw`](docs/workflows-overview.reladraw)). |
| [docs/how-subagents-work.md](docs/how-subagents-work.md) | Deep dive into worker launch, `orch_report` results, relays, inbox delivery, and watchdogs. |
| [docs/installation.md](docs/installation.md) | Installing, upgrading, uninstalling, framework resolution, and troubleshooting `bm`. |
| [docs/layout.md](docs/layout.md) | Authoritative source-to-installed file map, machine-home vs repo-mode paths, and consumer record ownership. |
| [pi-extensions/orch-dispatch.md](pi-extensions/orch-dispatch.md) | Reference for `bm_next`, `orch_consult`, `orch_status`, `orch_stop`, `orch_sweep`, and relay internals. |
| [docs/glossary.md](docs/glossary.md) | Canonical vocabulary for roles, `orch_report` outcomes, relays, and records. |
| [docs/contributing-checks.md](docs/contributing-checks.md) | Pre-commit hooks, Conventional Commits, branch naming, and no-attribution checks. |
| [docs/releasing.md](docs/releasing.md) | Automated `release-please` versioning and tarball release workflow. |

## Contributing

Install hooks once (`make hooks`) and run checks before opening a pull request:

```bash
make checks   # all pre-commit hooks: lint, privacy, shellcheck, ruff, markdownlint, framework-scope
make test     # extension tests, .github hook tests, and Python framework helper/scanner tests
npm test      # bm CLI test suite (run `npm ci` first to include the tarball pack test)
```

Commit messages and branch names follow Conventional Commits (`<type>/<lowercase-slug>`); see [docs/contributing-checks.md](docs/contributing-checks.md).

## License

MIT — see [LICENSE](LICENSE).
