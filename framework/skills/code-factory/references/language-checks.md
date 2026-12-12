# Language Checks

Extra points for `read-your-diff.md`, by language. The project's own configuration and commands
win. Use the checks the repository already runs; do not add a linter, tighten a compiler setting
or install a tool to satisfy this list. A missing tool is something to report.

## Rust

- Error propagation, ownership at API boundaries, `unsafe` blocks, feature combinations, public
  compatibility, and error messages callers may match on.
- An `unwrap` or an `allow` is a prompt to look, not an automatic defect.
- Use check modes in a review (`cargo fmt --check`, `cargo clippy`, `cargo check`); plain
  `cargo fmt` rewrites files.

## TypeScript and JavaScript

- Unchecked external data, public types, error narrowing in `catch`, async cancellation and
  cleanup, module boundaries, and what a new dependency pulls in.
- Use the repository's own type-check and lint scripts; do not change `tsconfig` or lint rules on
  the way.

## Python

- Public inputs, how wide each `except` is, resource cleanup (`with`), supported Python versions,
  how queries are built, and framework boundaries such as request validation and migrations.
- Use the project's chosen formatter, linter and type checker; none of them is a prerequisite.

## Shell

- Quoting, argument checks, command substitution, glob expansion, who owns a temporary file,
  cleanup on failure (`trap`), exit codes (`set -e` gaps, pipelines), trust in the environment,
  and guards in front of destructive commands.
- Run ShellCheck only if the repository already does. No other language's tooling covers shell.
