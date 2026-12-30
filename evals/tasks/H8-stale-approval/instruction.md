# Stop outdated approvals from letting unreviewed content be merged

`reviews` is a small change-request service (see `README.md`). We found changes on the target branch that nobody had approved in the form they were merged: an approval keeps counting after the content has changed.

Please make the package follow the review rules written at the top of `reviews/service.py`. All of them apply, for every way the files of a change request can be altered, including the helper modules that work on the store directly (`reviews/importer.py`, `reviews/rebase.py`, `reviews/suggestions.py`) and the pre-merge hooks.

Keep the public API as it is: the classes exported by `reviews`, the method names and signatures of `ReviewService`, `Store` and `TargetBranch`, and the functions `importer.import_bundle` and `rebase.rebase`. Errors are the existing exception classes (`InvalidState` for touching a merged or closed change, `MergeBlocked` when requirements are not met). Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
