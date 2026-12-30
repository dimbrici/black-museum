# Repository checks

Every check is a [pre-commit](https://pre-commit.com/) hook. Most come from upstream hook
repositories, pinned by tag; `pre-commit autoupdate` moves the pins. Seven hooks are local
because no upstream hook covers them: this repository's privacy rules, the extension test
suite, the pytest suites, the branch-name check, the commit-message guard, the framework
ring-boundary check (`framework/helpers/check_scope.py`), and the ban on explicit `any` in
TypeScript. Two hooks inspect
commit messages instead of files; see [Commit messages](#commit-messages).

## Install

pre-commit must be installed once, because `pre-commit install` writes a git hook that
calls the installed binary. Any of these works; the repository does not care which:

```bash
uv tool install pre-commit      # uv
pipx install pre-commit         # pipx
brew install pre-commit         # Homebrew
```

Then, in the clone:

```bash
make hooks
```

This installs three git hooks: pre-commit, commit-msg and pre-push. A plain
`pre-commit install` does the same, because `.pre-commit-config.yaml` lists all three in
`default_install_hook_types`. A clone without them
still commits; it just runs no checks. Repeat `make hooks` after a fresh clone, not after
every change.

The first run fetches the hook repositories into `~/.cache/pre-commit`; later runs use the
cache.

## Make targets

The `Makefile` wraps the commands, so nobody has to remember paths or flags.

| Target | Runs |
| --- | --- |
| `make checks` | `pre-commit run --all-files`, every hook on every file |
| `make checks-full` | the same, then `--hook-stage pre-push`, which runs the extension, repository-check and skill-script suites |
| `make fix` | the same hooks, which is where the autofix hooks live (whitespace, final newlines, Markdown) |
| `make test` | `node --test pi-extensions/test/*.test.mjs .github/tests/*.test.mjs framework/skills/*/tests/*.test.mjs` (testing the tracked `framework/helpers/relay-lib.sh`) plus the Python `pytest` suites under `framework/helpers/tests/`, `framework/skills/sketch-design/tests/` and `framework/skills/explore-feature/tests/` (through the `python-tests` hook, so pytest and PyYAML come pinned) |
| `make hooks` | `pre-commit install` for the pre-commit, commit-msg and pre-push stages |

`make checks` is the default target. The same two pre-commit commands run in CI on every
pull request, through the upstream `pre-commit/action`.

## What runs

| Hook | Source | What it enforces |
| --- | --- | --- |
| trailing-whitespace, end-of-file-fixer, mixed-line-ending, fix-byte-order-marker | pre-commit-hooks | whitespace, line endings, byte-order marks, with autofix |
| check-yaml, check-json | pre-commit-hooks | configuration files parse |
| check-merge-conflict | pre-commit-hooks | no conflict markers committed |
| check-added-large-files | pre-commit-hooks | 512 KB limit |
| check-executables-have-shebangs, check-shebang-scripts-are-executable | pre-commit-hooks | a shebang and an executable bit travel together |
| detect-private-key | pre-commit-hooks | private key blocks |
| detect-secrets | Yelp/detect-secrets | credentials and high-entropy strings |
| markdownlint | markdownlint-cli | Markdown structure, with autofix |
| jactionlint | jdx/jactionlint (maintained fork of rhysd/actionlint) | GitHub Actions workflow and composite action syntax and expressions, plus shellcheck over `run:` blocks when shellcheck is on PATH |
| zizmor | zizmorcore/zizmor-pre-commit | GitHub Actions security: template injection, broad permissions, unpinned actions, persisted credentials, Dependabot cooldown |
| shellcheck | shellcheck-py | shell syntax and static analysis |
| ruff | ruff-pre-commit | Python |
| repo-privacy | local, inline grep | machine paths, personal email addresses, replaced customer names |
| repo-tests | local, inline command, pre-push | `node --test` over the extension, `.github/tests/` and `framework/skills/*/tests/` suites |
| python-tests | local, `language: python` with pinned `pytest` and `PyYAML`, pre-push | `pytest` over `framework/helpers/tests/`, `framework/skills/sketch-design/tests/` and `framework/skills/explore-feature/tests/` |
| commit-message-guard | local, `.github/scripts/check-commit-message.sh`, commit-msg | no AI credit lines and no co-author trailer in any casing; the author, committer and signer are not an AI tool or agent |
| conventional-pre-commit | compilerla/conventional-pre-commit, commit-msg | the commit message follows Conventional Commits |
| branch-name | local, `.github/scripts/check-branch-name.sh`, pre-commit and pre-push | the branch starts with a Conventional Commit type, such as `feat/` or `fix/` |
| framework-scope | local, `framework/helpers/check_scope.py`, pre-commit (local commits only; CI skips it) | enforces the five-ring dependency rule (`portable < harness < roles < helpers < pi-extensions`) and zero cycles across `framework/` and `pi-extensions/`; the rings are listed in the script |
| no-explicit-any | local, `language: node` with pinned Biome, pre-commit | no explicit `any` in TypeScript (`suspicious/noExplicitAny`, every other rule off); herdr's own `herdr-agent-state.ts` is excluded |

`no-explicit-any` parses TypeScript but checks only that one rule; no hook type-checks it
or parses JavaScript on its own. The test suite loads those files for real, which is
stronger evidence than a syntax check, so `repo-tests` covers them.

Markdown link targets are not verified: markdownlint checks structure, and no maintained
hook checks relative targets without a nodeenv bootstrap or a Rust build from source. A
broken relative link in the docs is caught only by the reader.

## Commit messages

Two hooks govern the message, at different moments.

`conventional-pre-commit` runs at the `commit-msg` stage and requires a Conventional Commit:

```text
<type>[optional scope]: <description>

[optional body]

[optional footer(s)]
```

The type is one of `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`,
`revert`, `style`, `test`. The scope is optional. The description is required and starts
after the colon and one space. It accepts a scope without restricting which scopes may be
used.

Two examples:

```text
feat(checks): enforce conventional commit messages
fix: reject an empty description after the colon
```

A message that names no type, such as `updated the checks`, fails. So does a missing colon.

`commit-message-guard`, also at the `commit-msg` stage, rejects a message that:

- carries a co-author trailer, whoever it names and in any capitalization;
- credits an AI tool or agent with `generated with`, `generated by`, `written with`,
  `written by` or `assisted by`;
- contains a vendor no-reply trailer address;
- contains a tool session line such as `claude-session:`;
- contains the robot signature.

It also rejects a commit whose author, committer or signer is an AI tool or agent, such as
a name of `Claude` with a vendor no-reply address, or the bot login `claude[bot]`. A human name such as
`Devine Smith` passes, because tool names match only as whole words.

The guard does not judge spelling, grammar or factual accuracy. It reads the message file
git prepares and fails the commit before the commit exists. The same script has `--stdin`,
`--range A..B`, `--text` and `--identity` modes for scripts and audits:

```bash
.github/scripts/check-commit-message.sh --range 7098405
.github/scripts/check-commit-message.sh --identity 'dimbrici <43417646+dimbrici@users.noreply.github.com>'
```

`--range` checks every commit in the range: its message, author, committer and signer. It
prints the number of commits examined and every flagged commit, with the identity that
matched. If a commit is flagged for its identity, set `git config user.name` and
`user.email` to your own identity. A commit already made with an agent identity needs
`git commit --amend --reset-author`, or a rebase with
`--exec 'git commit --amend --no-edit --reset-author'`.

To commit without these checks, add `--no-verify`:

```bash
git commit --no-verify -m "updated the checks"
```

`--no-verify` skips every hook, not just the message hooks: the trailing-whitespace,
privacy and `repo-tests` checks do not run either. Use it for an emergency, and expect a
reviewer to ask why. A local commit made with `--no-verify` is not inspected later.

Squash merges are created on the server, where no local hook runs. That is how the existing
trailer lines reached `main`: three squash commits (`fbba10f`, `e8728d4`, `ef2a781`) carry
14 of them. So the `pr-title` job in `.github/workflows/pr-text.yml` runs the guard's `--text`
mode over `github.event.pull_request.title` and `github.event.pull_request.body` on every
pull request. That is the layer that binds a squash merge, because GitHub uses the PR text
as the squash commit message. Before that check, the job removes footer lines and session
links from the PR body with `.github/scripts/clean-pr-body.sh`, because some tools append
them and cannot be told not to. It then checks the current body, not the text in the event.
The cleaning step needs a write token, so it fails on a pull request from a fork.
The workflow also runs when the title or body is edited, so fixing a title re-runs the check.
It is separate from `checks.yml` so that an edit does not cancel a test run in progress.

What does not run where:

- `pre-commit run --all-files` runs neither message hook. That command runs file hooks only,
  and no file is a commit message, so `make checks`, `make checks-full` and the CI jobs
  verify file contents and not message wording.
- The pull-request check runs `--range` over every commit of the pull request, with the
  messages and the author, committer and signer identities. That catches a commit that
  bypassed the local hook with `--no-verify`, and it is the layer that sees a merge or rebase
  that keeps the original commits.
- A trailer already on `main` is not removed by this change. Removing it needs a history
  rewrite, which this repository does not do.

The local hook protects commits made in a clone with hooks installed. The pull-request check
protects the squash commit text. Neither one makes an unsafe message impossible if a
contributor bypasses both.

## Branch names

Every branch starts with a Conventional Commit type, a slash and a lowercase slug:

```text
feat/enforce-branch-names
fix/relay-review-bugs
docs/releasing
```

The types are the commit types: `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`,
`refactor`, `revert`, `style`, `test`. The slug is lowercase letters, digits, dots,
underscores and hyphens, starts with a letter or digit, and may nest with single slashes
(`feat/skills/slice-4`). `main`, Dependabot's `dependabot/...` branches and release-please's
`release-please--...` branch are allowed as they are. Anything else, such as an
agent-chosen `claude/project-thread-xxxx`, is refused.

Three layers apply the same rule:

- **Local hook.** `branch-name` runs `.github/scripts/check-branch-name.sh` at the pre-commit stage on
  the current branch, and at the pre-push stage on the remote branch being pushed to, so
  `git push origin HEAD:claude/x` fails too. A detached HEAD passes. Rename a branch with
  `git branch -m <type>/<slug>`.
- **Pull-request check.** The `pr-title` job in `.github/workflows/pr-text.yml` runs the same
  script on the head branch, which catches a push made without hooks.
- **Repository ruleset.** `.github/rulesets/branch-names.json` restricts branch creation on
  GitHub to the allowed prefixes, with no bypass, so a push that creates any other branch
  is refused by the server. Its patterns cannot check the slug, so the hook and the
  pull-request check still matter. It only restricts creation: branches that already exist
  keep working until they are renamed or deleted. A test checks that the file and the
  script allow the same prefixes.

GitHub does not read the ruleset file; an admin applies it once, and again after editing it:

```bash
# first time
gh api -X POST repos/dimbrici/black-museum/rulesets --input .github/rulesets/branch-names.json
# after a change: find the id, then replace it
gh api repos/dimbrici/black-museum/rulesets --jq '.[] | select(.name == "branch-names") | .id'
gh api -X PUT repos/dimbrici/black-museum/rulesets/<id> --input .github/rulesets/branch-names.json
```

## Configuration files

- `.pre-commit-config.yaml` — the hooks and their pins, plus two inline local hooks, the
  local commit-message guard and the branch-name hook.
- `.github/rulesets/branch-names.json` — the branch-creation ruleset, applied by hand (see
  [Branch names](#branch-names)).
- `.markdownlint.yaml` — long prose lines, deliberate repeat headings, embedded HTML and
  table pipe alignment are allowed; everything else must pass.

There is no `pyproject.toml` and no `uv.lock`: this is not a Python project. pre-commit owns
each hook's environment, so the repository only records the pins.

## Deliberate exceptions

- **No prettier.** Its pre-commit mirror bootstraps node through `nodeenv`, which fails on
  this machine, and running it over the prose documents rewrites them wholesale. Whitespace
  is covered by pre-commit-hooks; the formatting rules are: two spaces, LF endings, one
  final newline, no trailing whitespace. Make recipes keep their tabs, which are the
  separator rather than a formatting choice.
- **shellcheck ignores SC1091 and SC2034.** The helper templates source `relay-lib.sh` from
  the consumer's `.planning/`, which does not exist in this repository, and they assign
  placeholder variables that the generated script reads.
- **Secrets in the pin table.** The pinned SHA-256 digests in
  `pi-extensions/test/orch-events.test.mjs` are inline-allowlisted rather than baselined, so
  the allowlist sits next to the reason.
- **`checks:allow`.** Write alpha, beta, gamma instead of `masking`, `tskctl` and `trino`, the replaced customer names; a line that must name them carries this marker. <!-- checks:allow -->
- **No personal addresses.** Allowlisted exceptions are `example.com`, `example.org` and
  `*.users.noreply.github.com`; everything else is reported.

## Add a check

Add an upstream hook to `.pre-commit-config.yaml` and run `pre-commit autoupdate`. Only
when no upstream hook exists, add a `repo: local` hook. Keep a one-line check as an inline
`entry:`; put logic worth testing in `.github/scripts/` and its tests in `.github/tests/`, so
pre-commit can run it and `make test` can prove it. Scripts and tests for hooks, workflows
and other git or GitHub plumbing live under `.github/`, never under `pi-extensions/` or
`tools/`, which hold the product code.
