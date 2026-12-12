# Migrations

Read when a change moves callers, data or an interface from one form to another and cannot land
as one safe edit. Keep each behaviour change apart from the structural change so each can be
judged on its own.

## Baseline

- Write down the problem with one concrete example: a rule changed in three places, a lifetime
  nobody owns, a caller that must know internal ordering.
- Run the focused checks first and record what already fails, so a regression is told apart from
  an old failure.
- Pin behaviour that nothing protects yet with characterization tests. Where the behaviour is
  disputed, settle or record the dispute before you freeze it in a test.

## Pick a shape

- **Expand, then contract.** Add the new form beside the old, move callers over in batches that
  respect dependencies, remove the old form once no caller and no supported version needs it.
- **Branch by abstraction.** Put callers behind a contract, swap the implementation behind it,
  then remove the contract if it no longer earns its place.
- **Incremental replacement.** Route one bounded responsibility to the replacement, verify it,
  then move the rest. Never keep two sources of truth for the same thing.

Each step leaves the system usable. If a cutover must be atomic, say why, name the whole boundary
it crosses, and claim success only once that boundary passes.

## Persisted data

- Check what happens when old and new versions read and write the same data at once.
- A git revert does not roll data back. Say where restore or forward repair stops working, and
  run no destructive recovery without authorization.

## Plan and report

A plan names the evidence for the problem, the contract after the change, the steps with the
check for each, the recovery limits and what success looks like. The report adds what changed,
what ran, where it deviated from the plan and what risk remains.
