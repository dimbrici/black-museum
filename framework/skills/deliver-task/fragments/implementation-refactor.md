## This package is a refactor

Behaviour does not change. The metric named under Refactor above must move in its direction, measured by its command. Both are checked by code at handoff: the checks and any golden commands run on the base and on your branch head, their results must match, and the metric must be better on the head. Changing or deleting a test to get a green run is not allowed.

Use `refactor-code` to choose and apply each transform, in small steps that each leave the checks green. Use `measure-code` for extra numbers where running tests is allowed. A step that breaks behaviour is reverted to the last green commit, not patched forward.

In your report, give the metric on the base and on the head, and say for each structural claim what moved where.
