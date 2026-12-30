# Fold one change request into another
Two people sometimes open separate change requests that belong together. Let one absorb the other.

`ReviewService.absorb(cr_id, actor, other_id)` brings everything the open change `other_id` proposes into the open change `cr_id` and closes `other_id`. Title, description and author of `cr_id` stay.

A path that only one of them has is taken as it is there. If both have the path, the two proposals are combined by the line rules a rebase uses. `Conflict` is raised, with the paths in question, if they cannot be combined or if the two changes have different `base` content for a path they share.

The combined change stands to the target branch as its parts did: what would have been a conflict when merging `other_id` is still one when merging `cr_id`, until it is rebased.

The review rules at the top of `reviews/service.py` hold for the combined change as if the absorbed proposals had been written there. Verdicts on `other_id` are not carried over.

All suggestions on `other_id` that have not been applied become suggestions on `cr_id`, by the same user. `absorb` returns `{old suggestion id: new suggestion id}` for them; they are applied with `apply_suggestion` as usual, with its usual errors.

`NotFound` and `InvalidState` are raised as elsewhere, for either change; passing the same id twice raises `ValueError`. When an error is raised, neither change has been modified.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** The target's version of a file that only `other_id` touches has moved on since `other_id` was opened. **Must:** The absorbed path keeps the base from `other_id`, so merging the combined change raises `Conflict` instead of silently overwriting the newer target text. **Follows from:** "what would have been a conflict when merging `other_id` is still one when merging `cr_id`"; `edit` in `service.py` would set the base to the current target text.
2. **Situation:** The author of `other_id`, or somebody who edited it, has approved `cr_id` or approves it after the absorption, while a third person called `absorb`. **Must:** Their approvals do not count. **Follows from:** "as if the absorbed proposals had been written there"; `service.py` rules: no approval counts from "anyone who has changed the files", but `Store.save` adds only the actor.
3. **Situation:** `cr_id` already contains exactly what `other_id` proposes. **Must:** The approvals on `cr_id` keep counting and neither the actor nor the people behind `other_id` become contributors. **Follows from:** `service.py` rules: "Actions that leave the files identical … keep approvals", and people are excluded for changes "that altered" the files.
4. **Situation:** One change deletes a file that the other one edits. **Must:** `Conflict` is raised for the path, rather than the deletion being taken for "does not have this path" and overwritten. **Follows from:** "If both have the path, the two proposals are combined by the line rules a rebase uses"; `models.py`: `None` in `files` means the change deletes the file; `merge_text` calls this an edit/delete conflict.
5. **Situation:** `other_id` has an unapplied suggestion for a file that has since been dropped from it or turned into a deletion. **Must:** The absorption succeeds, the suggestion is carried over with a new id, and applying it raises `Conflict` as usual. **Follows from:** "All suggestions on `other_id` that have not been applied become suggestions on `cr_id`"; `suggestions.add` raises `NotFound` for a path the change does not edit, so reusing it as it is fails.
6. **Situation:** Some shared paths can be combined and two others conflict. **Must:** `Conflict.paths` names both conflicting paths, `other_id` is still open, and files, suggestions and approvals of both changes are as before. **Follows from:** "`Conflict` is raised, with the paths in question" and "When an error is raised, neither change has been modified".
