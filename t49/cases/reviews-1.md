# Open a change that reverts a merged one
When a merged change turns out to be bad, people rebuild the old files by hand. Add this to the service.

`ReviewService.revert(cr_id, actor)` opens a new change request that takes back what the merged change `cr_id` did to the target branch, and returns the new id. The author is `actor` and the title is `Revert #<id>: <title of the merged change>`. From then on it is an ordinary change: it needs its own reviews, and the target stays as it is until it is merged.

For every file the merged change altered on the target, the new change proposes the text from right before that merge, or the deletion of a file that did not exist then. Work that reached the target later is kept: such edits are combined with the revert by the line rules a rebase uses. If that is not possible, `Conflict` is raised with the paths in question.

The new change contains only files for which there is something to take back on the current target. If there are none, or if `cr_id` is not merged, `InvalidState` is raised. An unknown id raises `NotFound`. When an error is raised, no change request has been created.

The new change is based on the target as it is when `revert` is called, so without further movement on the target it can be merged once approved. The merged change request itself is not modified. A merged revert can be reverted in the same way.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** After the merge somebody else changed other lines of one of the files on the target, and the revert is then approved and merged. **Must:** The proposed text takes back only the merged lines and keeps the later ones, and the merge goes through because the base is the current target text. **Follows from:** "Work that reached the target later is kept" and "based on the target as it is when `revert` is called"; `_merge` in `service.py` compares `base` with the target.
2. **Situation:** The merged change created a file, and a later change edited that file. **Must:** `Conflict` is raised for the path instead of proposing to delete the file together with the later work. **Follows from:** "Work that reached the target later is kept"; `merge_text` in `rebase.py` treats edit against delete as a conflict.
3. **Situation:** One of the files has already been put back by hand on the target (or the created file has been deleted again), while others have not. **Must:** That file is left out without a conflict and the others are reverted. **Follows from:** "contains only files for which there is something to take back on the current target".
4. **Situation:** A pre-merge hook removed a path from the change while merging, and the target file at that path has nothing to do with the merge. **Must:** The path is not part of the revert, although the merged change's `base` still has an entry for it. **Follows from:** "For every file the merged change altered on the target"; `_merge` in `service.py` replaces `cr.files` with the hook's result but never removes entries from `cr.base`.
5. **Situation:** Several files conflict with later work on the target while others could be reverted. **Must:** `Conflict.paths` names all conflicting paths, and no change request exists for the files that would have worked. **Follows from:** "`Conflict` is raised with the paths in question" and "no change request has been created"; `rebase` in `rebase.py` collects all conflicts in the same way.
6. **Situation:** The merged change contained a file whose proposed text was the same as on the target, and that file was edited later. **Must:** The file is not part of the revert and its later edit neither conflicts nor asks for an owner's approval. **Follows from:** "For every file the merged change altered on the target" and "only files for which there is something to take back"; `create` and `edit` accept text equal to the target's.
