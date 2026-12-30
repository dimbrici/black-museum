# Make applying change sets survive crashes

`changekit` applies several file operations to a workspace with a journal (see `README.md`). Users who lost power or killed the process half-way through have ended up with half-applied workspaces, text appended twice, renames that fail on resume, and `recover` itself crashing.

Please make it keep every guarantee listed at the top of `changekit/applier.py`.

`changekit/fs.py` is the model of the disk, including how a crash behaves; keep it as it is (tests rely on its `fault` hook) and do all disk changes through it. Keep the public API: the names exported by `changekit`, `Applier.apply` / `Applier.recover` and their return values, `History.applied()`, and `status.tree(fs)`. The format of the journal is internal and yours to change. Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
