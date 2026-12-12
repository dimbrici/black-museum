# Read Your Own Diff

The metric gates (CRAP, duplication, mutation) find what a tool can count. This checklist finds
what it cannot. Apply it to the code you wrote or touched, before you call the change done.

## Before you change anything

- Read the callers, the tests and the nearby code. Name the intended behaviour, the trust
  boundaries and the ways it can fail.
- Look at staged, unstaged and untracked work. In a dirty tree `HEAD` is not where the task
  started; keep your edits apart from what was already there.
- Look for an existing helper before you add a helper, wrapper or dependency.

## The checklist

- **Correctness first.** Never drop validation, a security check, error handling or a
  compatibility guard to make the code shorter.
- **Plain control flow.** Straight branches and clear names beat clever expressions and chains
  of forwarding wrappers.
- **Split by responsibility, not by size.** Split a function when it does two jobs. A maze of
  tiny helpers is not an improvement.
- **Share only what is truly shared.** Code that looks alike but serves different contracts or
  owners may stay apart, whatever the duplication score says.
- **Failures and lifetimes are visible.** Handle each error on purpose. Release what you
  acquire. Think about cancellation, timeouts and work left half done. No swallowed errors, no
  unbounded retries.
- **Comments give reasons.** Say why, not what. Delete stale comments, debug prints and
  leftover scaffolding in code you own.
- **Security.** Look for secrets, unescaped input, path traversal, injection, missing
  authorization, unsafe temporary files, new dependencies and access that got wider. Report one
  with its boundary, evidence, impact and the next check.
- **Fewer lines is not the goal.** A temporary variable, explicit type or extra branch is fine
  when it makes the code clearer or safer.

Language-specific points are in `language-checks.md`.

## Tests that carry evidence

- Take the expected value from the contract, a worked example or a trusted fixture. A test that
  recomputes it the way the code does repeats the code's bug.
- For a bug, see the old code fail the new test for the right reason. A failure from missing
  setup or a different exception proves nothing. If the old code cannot run, say so.
- Prefer real, deterministic collaborators. Use a double for a reason you can name: injected
  faults, time, an unavailable or slow service, cost. Assert call counts or order only when the
  interaction is itself the contract.
- Before deleting a test, name what it protects and show another test still covers it. Never
  weaken an assertion, skip a failure or regenerate a snapshot to get a change through.

## Finish

- Fix what you find in the code you touched; do not just list it. Ask before cleanup outside the
  task, a public-interface change, a new dependency or a wider redesign.
- A failing check comes before any optional cleanup.
- If an edit goes wrong, undo only that edit. Never discard work that was not yours.
- Report what changed and what you ran. Name what you did not verify. Passing tests are evidence,
  not proof.

## Review-only

When asked only to review, or told not to edit, stay read-only: apply the checklist and report
findings, change no file, and run no tool that rewrites files (formatters included).
