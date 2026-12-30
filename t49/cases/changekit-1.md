# Produce the change set that undoes another one
Before a risky release we want to have the way back ready as a file. Add `changekit/undo.py` with

`undo_for(fs, changeset, undo_id) -> ChangeSet`

It is called before `changeset` is applied and returns a change set with the id `undo_id`. Applying `changeset` and then the undo leaves all user files exactly as they were before the two. The state it starts from is the one `Applier(fs).apply(changeset)` would start from. It does not apply `changeset`.

The undo must be safe to use later. If a file that `changeset` altered is no longer as `changeset` left it, applying the undo raises `PreconditionFailed` and the workspace is left untouched. Files that `changeset` did not alter play no part in the undo.

`undo_for` raises what `apply` would raise if `changeset` cannot be applied, `PreconditionFailed` if it has already been applied, and `ValueError` if `undo_id` equals its id.

Also add `manifest.dumps(changeset) -> str`, the counterpart of `loads`: `loads(dumps(cs)) == cs` for every change set.

On the command line, `ROOT MANIFEST --undo FILE` applies the manifest as before and leaves the undo's manifest in `FILE`, which is written before anything is applied. The undo's id is the change set's id with `undo-` in front. A change set that has been applied already is still reported as `skipped` with exit status 0. Export `undo_for` from `changekit`.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** The change set replaces a file by a directory of the same name (delete `conf`, write `conf/main.ini`), or the other way round. **Must:** The undo can be applied and restores the original file, which requires its deletions to come before its writes. **Follows from:** "leaves all user files exactly as they were"; `applier.py` guarantees allow such replacements, and `plan` in `validate.py` rejects a write where a directory still has files or a parent is a file.
2. **Situation:** The process died while applying an earlier change set, and `undo_for` is called for the next one before anybody has recovered. **Must:** The undo restores the state after the earlier change set has been completed, not the half-applied files on disk. **Follows from:** "The state it starts from is the one `Applier(fs).apply(changeset)` would start from"; `applier.py`: `apply` "first completes any interrupted change set".
3. **Situation:** The same command with `--undo FILE` is run a second time after the change set has been applied, for example after a crash or by a script. **Must:** It prints `skipped` and exits with 0, and `FILE` still holds the original, working undo. **Follows from:** "still reported as `skipped` with exit status 0" and "leaves the undo's manifest in `FILE`"; an undo worked out from the changed files would restore nothing.
4. **Situation:** The change set writes a file with the content it already has, or changes it and changes it back, and the file is edited later. **Must:** The undo still applies and leaves that later edit alone. **Follows from:** "Files that `changeset` did not alter play no part in the undo".
5. **Situation:** The change set deleted or renamed a file, and somebody has since created a new file at the old path. **Must:** Applying the undo raises `PreconditionFailed` and the new file survives. **Follows from:** "If a file that `changeset` altered is no longer as `changeset` left it"; `Write` without `expect` overwrites whatever is there, and `expect=None` means "must not exist" (`model.py`).
6. **Situation:** One path is touched by several operations of the set, for example written, appended to and then renamed. **Must:** The undo's checks use the final contents and it restores the original ones, so it applies cleanly right after the change set. **Follows from:** "Applying `changeset` and then the undo leaves all user files exactly as they were"; `applier.py`: each operation sees "the result of the ones before it".
