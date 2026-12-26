# Deliver Task: refactor packages

Standalone behaviour-preserving refactors, moved out of `SKILL.md`. Read this when a package has a `refactor` block.

## Refactor packages

A standalone refactor (a structural change with no new behaviour, not part of a feature) is an ordinary package with a `refactor` block. It follows this lifecycle, on the route its risk chooses like any other package; a large refactor is not HIGH for its size alone.

- **Entry.** `review-structure` (discover mode, boundaries mode when the change crosses packages, layers or ownership) diagnoses the target, and the complexity gate in `code-factory` (`references/anti-overengineering.md`) may reject the plan. The human authorizes the owned paths before any edit. A backlog entry is not authorization.
- **Contract.** The `refactor` block names one `metric` that must improve, the `measure` command that prints it as a number, its `direction` (`lower` by default), and optional `golden` commands whose output must not change. Test commands go in `checks`, not in `golden`: their output changes with every added test. Use `measure-code` numbers where crapper, dryer and mutator are installed; otherwise a module or edge count from a structure scan. A refactor that cannot name its metric does not start. The diagnosis's not-to-change list becomes `protected_paths`, and the `checks` are the battery that proves behaviour.
- **Proof.** The handoff check runs the battery and the golden commands on the base and on the branch head, and the measure on both: the base must be green, the results must match, and the metric must be strictly better on the head. The reviewer then judges what code cannot: structure changed rather than moved, no scope creep, no abstraction the metric does not pay for.
- **Failure.** A step that breaks behaviour is reverted to the last green commit, not patched forward. Everything else follows Fix and Finish above.

A refactor that a feature needs stays inside that feature's package and needs no `refactor` block.
