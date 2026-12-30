# Let a change wait for other changes
We often split work into several change requests that must land in order. Let a change depend on others.

New methods of `ReviewService`:

- `add_dependency(cr_id, actor, on)`: change `cr_id` may not be merged before change `on` is merged. Adding the same one again changes nothing.
- `remove_dependency(cr_id, actor, on)`: takes it back; does nothing if there is no such dependency.
- `dependencies(cr_id)`: the sorted ids the change depends on, whether merged yet or not.

An unknown id, in either position, raises `NotFound`. Changing the dependencies of a merged or closed change raises `InvalidState`. `add_dependency` raises `ValueError` if it would leave changes waiting for each other.

A dependency is one more requirement for merging. While `on` has not been merged, `status(cr_id).missing` contains `depends on #<on>`, the change is not mergeable, and `merge` raises `MergeBlocked` with that reason. Declaring dependencies does not touch the files, so approvals are kept.

Auto-merge takes dependencies into account: a change with auto-merge enabled is merged as soon as its last unmet requirement goes away, also if that requirement was a dependency. The existing rules for auto-merge still hold, in particular about the content it was enabled for. Update the rules at the top of `reviews/service.py` accordingly.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** Merging change 1 sets off the auto-merge of a dependent change that cannot be merged, for example because both touch the same file, while other dependents could be merged. **Must:** `merge` of change 1 succeeds without raising, the failing one stays open, and the other dependents are merged. **Follows from:** `service.py` rules: "A failed automatic attempt does not make `approve` or `dismiss` raise", and task: "The existing rules for auto-merge still hold" and "merged as soon as its last unmet requirement goes away".
2. **Situation:** Change 3 depends on 2 and 2 depends on 1; 2 and 3 are approved with auto-merge on, and 1 is merged. **Must:** Both 2 and 3 are merged, in that order, by the one call. **Follows from:** "merged as soon as its last unmet requirement goes away, also if that requirement was a dependency", which applies to 3 when 2 merges.
3. **Situation:** The dependency itself is merged by auto-merge, triggered by an approval or a dismissal, and not by a call to `merge`. **Must:** Waiting changes with auto-merge on are merged just the same. **Follows from:** "as soon as its last unmet requirement goes away"; `_try_auto_merge` in `service.py` calls `_merge` directly and bypasses `merge`.
4. **Situation:** An approved change with auto-merge on waits only for one dependency, and that dependency is removed with `remove_dependency`. **Must:** The change is merged right away. **Follows from:** "merged as soon as its last unmet requirement goes away"; today only `approve`, `dismiss` and `enable_auto_merge` trigger an attempt.
5. **Situation:** Change 1 depends on 2 and 2 on 3, and somebody makes 3 depend on 1. **Must:** `ValueError` is raised and the dependencies of 3 are unchanged. **Follows from:** "raises `ValueError` if it would leave changes waiting for each other", which also holds through intermediate changes.
6. **Situation:** A change that others depend on is closed without being merged. **Must:** The dependents stay blocked, with `depends on #<id>` in `missing`, until the dependency is removed. **Follows from:** "While `on` has not been merged"; `models.py` has `closed` as a state of its own, so "no longer open" is not the same as merged.
