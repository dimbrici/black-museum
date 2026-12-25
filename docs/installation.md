# Installing bm

`bm` is the CLI that sets up a machine (`update`, which npm runs when you install the CLI), points a repository at that setup (`init`, `check`) and updates itself (`upgrade`).
Its package name is `@dimbrici/bm`, and it ships as a tarball attached to each GitHub Release.
It is not on the npm registry.
For how a release is made, see [releasing.md](releasing.md).

## Install

Install the latest release:

```bash
npm i -g https://github.com/dimbrici/black-museum/releases/latest/download/bm.tgz
```

Install a specific release:

```bash
npm i -g https://github.com/dimbrici/black-museum/releases/download/v<x.y.z>/bm.tgz
```

Run once without installing:

```bash
npx -y https://github.com/dimbrici/black-museum/releases/latest/download/bm.tgz <verb>
```

## What the install sets up

Installing the CLI runs `bm update --postinstall` once, from the package itself and with no network except the pi package download:

- the framework (roles, skills, helpers) in `~/.pi/agent/orch/framework/`;
- the pi extensions in `~/.pi/agent/extensions/`;
- the [optional pi packages](#optional-pi-packages), pi-meter by default;
- the provider overrides in `~/.pi/agent/models.json`: the `bm.providerOverrides` table of this package's `package.json` is merged in, a key you already set is never replaced, and nothing else in the file moves. Today it turns off strict tool schemas for Copilot Haiku.

A setup problem never fails `npm i -g`: the install prints a warning and finishes. npm also skips the step with `--ignore-scripts`. Either way, run `bm update` yourself, or run `bm init` in a repository: it checks the machine setup first and repairs it when it is missing or stale.

## Set up a repository

```bash
cd your-project
bm init
```

`bm init` makes `.planning/orch/` point at the machine setup instead of holding its own copy:

- links for `roles/*` (except `models.yaml` and `checks.yaml`), `skills` and `relay-lib.sh`, so upgrading the CLI upgrades every repository at once;
- `roles/models.yaml`, a real file seeded once and never overwritten, because it is yours;
- `roles/checks.yaml`, seeded the same way: the checks that run on a finished change, and under `commands` the ones a package has to pass, such as your test commands, each for every package or only for the folders it belongs to. Its `questions` are the yes/no questions that set the risk of each task; add what goes wrong in your repository. Delete a line to turn a check off, name your sensitive paths, or add a command of your own;
- a managed block in `.gitignore` for the links and for `.planning/ledger/`, so machine-local files stay out of commits. Specs, decisions and docs under `.planning/` stay committable.

A repository an older `bm init` copied into is migrated: the copies it listed are replaced by links and its `init-record.json` is removed. A file under `.planning/orch/` that is neither a link nor listed there stops the run (exit 5) until you pass `--overwrite`. Files git already tracks stay tracked; untrack them with `git rm --cached`.

`bm check` reports a stale machine setup, a missing or wrong link, a missing `models.yaml` or `checks.yaml`, routing drift and a missing `.gitignore` block (exit 4). `bm init --dry-run` prints the plan and writes nothing.

## Verify

```bash
bm --version
```

The output is `<version> (<shortSha>)`: the package version and the commit the framework payload was built from.

## Upgrade and uninstall

Upgrade a globally installed `bm` to the latest release:

```bash
bm upgrade
```

Other upgrade options:

- Preview without installing: `bm upgrade --dry-run`
- Install a specific release: `bm upgrade --to v<x.y.z>` (or `--to <x.y.z>`)
- Reinstall the current version: `bm upgrade --force`

`bm upgrade` checks the latest GitHub Release redirect, delegates the in-place install to `npm i -g` in the prefix where `bm` is installed, and verifies the resulting version.
Upgrading the CLI installs a new package, whose install step runs `bm update` again. Repositories follow through their links, so there is nothing to run inside them.

When a new version no longer ships a file, `bm update` removes the old copy. It does so only for files that it installed itself and that nobody changed since; it keeps their names and hashes in `install-record.json`, in the framework folder. Any other file in a folder that `bm` manages stops the update with `blocked (foreign)`, and nothing is written. A machine set up before that list existed can stop this way once: if you did not add the file it names, delete it and run `bm update` again.

If you are upgrading from a release before `bm upgrade` existed (or from a broken install), rerun the `npm i -g` install command above.

Uninstall with:

```bash
npm rm -g @dimbrici/bm
```

## Optional pi packages

`bm update` also installs optional pi packages, with `pi install`, into your personal pi settings:

```bash
bm update
```

| Package | What it does | Installed by default |
| --- | --- | --- |
| `meter` | [pi-meter](https://github.com/dimbrici/pi-meter) records what each pi session costs. | yes |

- `--without meter` removes it and `--with meter` adds it back. Both flags can be repeated.
- `bm` remembers the flags you gave in `~/.pi/agent/orch/framework/package-choices.json`, so later installs keep your choice.
- The list and the pinned versions are the `bm.piPackages` table in this project's `package.json`. A new pin reaches you with `bm upgrade`.
- This step needs `pi` on `PATH`. Without it `bm update` exits 3 and `bm init` warns and carries on; run `bm update` after installing pi.

## Requirements

- `bm` needs `node >= 22`; `init` and `check` exit 3 (`prerequisite`) on an older runtime and name the upgrade.
- npm, to install the tarball.
- No git binary and no checkout for `update`, `init` and `check`.

## Framework resolution

The installed package carries three things: `dist/bm.js` (an esbuild bundle of the CLI), the `framework/` payload, and `.bm-framework.json`.
The marker holds `{schemaVersion, sha, shortSha}` and names the commit the package was built from.
So an installed `bm` resolves the same shas a checkout does.

The framework root is chosen in this order:

1. An explicit `--framework <path>` flag.
2. The `$BM_FRAMEWORK` environment variable.
3. The installed package itself.

## Running from a checkout

From a clone of the repository, run the source directly:

```bash
node tools/bm/cli.ts <verb>
```

This needs Node 23.6 or newer, or Node 22.18 or newer, which strips types by default.
A checkout has no marker file, so shas come from git history.

## Why git installs are unsupported

`npm i -g github:dimbrici/black-museum` does not work.
npm skips `prepack` for git dependencies, so the bundle and the marker are never built.
Adding a `prepare` script does not fix it: global git installs then fail with `esbuild: command not found`.
Use the release tarball instead.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| Exit code 3, `prerequisite` from `init` or `check` | Node older than 22 | Upgrade Node |
| `bm: command not found` after install | npm's global bin directory is not on `PATH` | Run `npm prefix -g` and add its `bin` directory to `PATH` |
| `EEXIST` on install | Another package already owns the `bm` bin | Run `npm rm -g` on the other package, then install again |
| `404` on `releases/download/v<x.y.z>` | That release has no tarball attached | Check the release page; see recovery in [releasing.md](releasing.md) |

## The rename from yet-another-harness

The harness and its repository are now called `black-museum`.
The command `yeah` is now `bm`, and the package `@dimbrici/yeah` is now `@dimbrici/bm`.

An old `yeah` cannot upgrade itself to `bm`: the package name and the release asset both changed.
Remove it, then install `bm` with the first command on this page, after a release that carries `bm.tgz` is out:

```bash
npm rm -g @dimbrici/yeah
```
