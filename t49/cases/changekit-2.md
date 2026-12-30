# Add operations for whole directories
Reorganising a project takes one `Rename` or `Delete` per file today. Add two operations on directories to `changekit/model.py` and export them from `changekit`:

- `MoveTree(src, dst)`: moves every file below the directory `src` to the same relative place below `dst`.
- `DeleteTree(path)`: deletes every file below the directory `path`.

They are operations like the existing ones: they can stand anywhere in a change set, can be used wherever the others can, and all guarantees at the top of `changekit/applier.py` hold for them. In a manifest their kinds are `movetree` and `deletetree`, with the field names above.

`src` and `path` must be directories with at least one file somewhere below them. At `dst` there must be nothing yet: neither a file of that name nor any file below it. `dst` may lie inside `src`: `MoveTree("docs", "docs/old")` moves `docs/a.txt` to `docs/old/a.txt`. Otherwise `PreconditionFailed` is raised, as for the other operations.

In the preview the two are shown as `movetree <src> -> <dst>` and `deletetree <path>`, indented like the other operations.

As with single files, directories needed at the destination are created and directories left empty by the operation are removed. The contents of the moved files do not change. Existing manifests and change sets behave exactly as before.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** Earlier operations of the same change set write a new file below `src`, delete one there or rename one away. **Must:** The tree operation works on the files as they are at that point: the new file is moved or deleted too, and the removed one does not come back or cause a failure. **Follows from:** `applier.py`: operations take effect in order, "each seeing the result of the ones before it"; task: "can stand anywhere in a change set".
2. **Situation:** Two directories are swapped through a temporary name in one change set, or `dst` is cleared by a `DeleteTree` just before the move, while files are still on disk at `dst`. **Must:** The change set is applied, because at that point in the sequence there is nothing at `dst`. **Follows from:** "At `dst` there must be nothing yet" together with `applier.py`: "exactly as if run one at a time (so renames may be chained or used to swap two files …)".
3. **Situation:** The workspace has a sibling whose name begins with the directory's name, such as `lib` next to `lib2/x` or `lib.txt`. **Must:** Only files below `lib/` are moved or deleted, and `lib2` at the destination does not count as something at `lib`. **Follows from:** "every file below the directory" and "neither a file of that name nor any file below it".
4. **Situation:** A manifest with the new operations is applied with the command line tool. **Must:** It is previewed and applied like any other, without an error from the preview or the decoding. **Follows from:** "can be used wherever the others can"; `cli.py` prints `preview(changeset)` before applying, and `describe` raises `TypeError` for an operation it does not know.
5. **Situation:** A parent of `dst` is an existing file, for example `MoveTree("docs", "notes/docs")` with a file `notes`. **Must:** `PreconditionFailed` is raised before anything is changed, and no journal is left behind. **Follows from:** `applier.py`: "if any operation cannot be applied, `apply` raises `PreconditionFailed` and the workspace is left untouched"; `plan` in `validate.py` makes this check for the other operations.
6. **Situation:** `dst` lies inside `src` and `src` has files in subdirectories, some with the same names as files further up. **Must:** Every file is moved exactly once with its own content: `docs/a.txt` to `docs/old/a.txt` and `docs/sub/a.txt` to `docs/old/sub/a.txt`. **Follows from:** "`dst` may lie inside `src`" and "to the same relative place below `dst`", so files already moved are not picked up again.
