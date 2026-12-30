# Show a reviewer what changed since their review
Reviewers who come back to a change have to read all of it again. Let them see what is different from the content they judged.

`ReviewService.changes_since_review(cr_id, user)` compares the content that `user`'s current verdict (approval or changes requested) is about with the change's files now. It returns `{path: (then, now)}` with an entry for every path that differs, and `{}` if nothing does. `then` and `now` are what the change proposed for the path: its full text, `None` for a deletion, or the new constant `ABSENT` if the path was not part of the change. `ABSENT` lives in `reviews/models.py` and is exported from `reviews`.

It works whatever way the files were changed (see the README), and for change requests in every state. It only reads: calling it modifies nothing.

`NotFound` is raised if the change does not exist, if the user has no verdict on it, or if the verdict is about a content this change never had (`approve` and `request_changes` accept any `seen`, and that stays so).

Change requests live only in memory, so no old data needs to be converted.

Also add `render.since_review(service, cr_id, user)`, which returns one line per changed path, sorted by path: `added <path>` if it was absent then, `dropped <path>` if it is absent now, `changed <path>` otherwise, joined by newlines. Without changes it returns `no changes since your review`.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** A reviewer passes `seen` for the content they were shown, but the files were edited before the verdict arrived. **Must:** The comparison starts from the content named by `seen`, so the edit made in between is shown. **Follows from:** "the content that `user`'s current verdict … is about"; `service.py` rules: with `seen`, "the verdict is then about that content, even if the files have changed in the meantime".
2. **Situation:** The content a reviewer judged was produced by a bulk import, a rebase or a pre-merge hook of a blocked merge, and was replaced by a further change before the verdict was given with `seen`. **Must:** That content is still known and compared against, without `NotFound`. **Follows from:** "whatever way the files were changed (see the README)"; `import_bundle` and `rebase` save through the store and never call the service.
3. **Situation:** The verdict's `seen` is the content the change was created with, and the files had been edited before the verdict was given. **Must:** The original files are known and the edit is shown. **Follows from:** `NotFound` is only for "a content this change never had"; `create` stores the change with `Store.add`, not with `Store.save`, where every modification goes through.
4. **Situation:** A path that the change deleted is dropped from the change, or a deletion is added for a path that was not in it. **Must:** The path is reported as `(None, ABSENT)` or `(ABSENT, None)` and not treated as equal. **Follows from:** "`None` for a deletion, or the new constant `ABSENT`"; `service.py` rules: content is "the set of paths in the change and, for each, its proposed text (or its deletion)".
5. **Situation:** A reviewer approved, and merging then let a hook rewrite the files before the change was merged (another approval covered the new content). **Must:** The call works on the merged change and shows the hook's rewriting, without `InvalidState`. **Follows from:** "for change requests in every state" and "It only reads"; `Store.save` refuses any write to a merged or closed change.
6. **Situation:** A maintainer has dismissed the user's verdict. **Must:** `NotFound` is raised until the user gives a new verdict. **Follows from:** "if the user has no verdict on it"; `dismiss` in `service.py`: "A maintainer removes `user`'s verdict".
