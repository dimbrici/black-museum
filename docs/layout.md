# Source layout and installed paths

This reference maps editable files in this repository to where `bm` installs them and defines which directories belong to the consumer repository.

## Two install modes

`bm` supports two distinct installation modes (implemented in [`tools/bm/map.ts`](../tools/bm/map.ts)):

1. **Machine setup (`bm update`) — offline, once per machine.** Run by npm when the CLI is installed. Installs the framework payload from the package into `~/.pi/agent/orch/framework/.planning/orch/` and `pi-extensions/**` into `~/.pi/agent/extensions/**`, then installs the [optional pi packages](installation.md#optional-pi-packages) with `pi install` and merges the provider overrides into `~/.pi/agent/models.json`.
2. **Repo mode (`bm init`, `bm check`) — offline, once per repository.** Points one consumer repository at the machine setup: `<project>/.planning/orch/` holds links into `~/.pi/agent/orch/framework/.planning/orch/`, plus `<project>/.planning/orch/roles/models.yaml` and `checks.yaml`, each seeded once, and a managed block in `<project>/.gitignore`. Repo mode never touches `~/.pi/agent/extensions/` or `<project>/.pi/`; if the machine setup is missing, `bm init` runs the update first.

`bm open`, `bm next`, `bm verdict` and `bm findings` install nothing. `bm findings` prints what the reviews of all packages said about their plans (`framework/helpers/plan_findings.py`). The other three take one package from the request to the merge, for an agent that works without the Orchestrator: they run the engine of `orch_open` and `orch_run` (`pi-extensions/lib/package-commands.ts`, bundled into the CLI) with the helpers that `bm init` linked, and keep the same record in `<project>/.planning/ledger/`. [`client.md`](../framework/roles/client.md) says how to use them.

## Source-to-installed placement map

Paths under `.planning/orch/` below are relative to `~/.pi/agent/orch/framework/` (machine setup); in a repository the same paths are links to them, except `roles/models.yaml` and `roles/checks.yaml`, which are the repository's own.

| Source path | Installed path or status |
| --- | --- |
| `framework/roles/**` (except `models.yaml` and `checks.yaml`) | `.planning/orch/roles/**` (framework-owned) |
| `framework/roles/models.yaml` | `.planning/orch/roles/models.yaml` (seed-only; created once, never overwritten) |
| `framework/roles/checks.yaml` | `.planning/orch/roles/checks.yaml` (seed-only; which checks run on a finished change) |
| `framework/skills/**` | `.planning/orch/skills/**` (framework-owned; kept outside `.agents/skills/` auto-discovery) |
| `framework/helpers/routing_lookup.py` | `.planning/orch/roles/routing_lookup.py` (executable `0755`) |
| `framework/helpers/resolve_skills.py` | `.planning/orch/roles/resolve_skills.py` (executable `0755`) |
| `framework/helpers/relay-lib.sh` | `.planning/orch/relay-lib.sh` (executable `0755`) |
| `pi-extensions/**` | `~/.pi/agent/extensions/**` (machine setup only; entry files must travel beside `lib/`) |
| `framework/helpers/check_scope.py` | Repository pre-commit check only; excluded from consumer payload |
| `framework/helpers/tests/**` | Repository test suite only; excluded from consumer payload |
| `.uml/` | Local uml-viewer output, not committed; `check_scope.py --write-policy .uml/policy.json` writes the ring policy for drawing the page |
| `tools/bm/**` | Source for the `@dimbrici/bm` CLI (`dist/bm.js` is bundled at pack time) |
| `docs/**` | Supporting documentation (including historical `docs/legacy/REVIEWER-BRIEF-template.md`); excluded from payload |
| `README.md`, `LICENSE`, `CHANGELOG.md` | Repository root docs and license (`LICENSE` and `package.json` ship with the npm tarball) |
| `.github/**`, `.pre-commit-config.yaml`, `Makefile`, `release-please-config.json`, `.release-please-manifest.json` | Repository CI, hooks, and release automation; excluded from payload |

The relay library expects the installed `.planning/orch/` layout; edit files in `framework/`, not inside installed copies.

## Consumer-owned records (protected)

`bm` guards six consumer-owned directories and refuses any write that resolves inside them:

- `.planning/ledger/` — Orchestrator sole writer (task and decision-item state).
- `.planning/specs/` — Architect sole writer (living specifications).
- `.planning/decisions/` — Architect sole writer (append-only decision log and process records).
- `.planning/docs/` — Existing consumer documentation.
- `.planning/workflow/` — Existing legacy workflow files.
- `.planning/orch/handoffs/` — Consumer handoff notes.

`docs/SPEC.md`, the rules every change must respect, belongs to the project too. `bm` never writes in `docs/`; the package that alters a rule changes the file.

Any layout or ownership change must update [`tools/bm/map.ts`](../tools/bm/map.ts), [`package.json`](../package.json), and this file together.
