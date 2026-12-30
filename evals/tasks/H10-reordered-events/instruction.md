# Make the job tracker cope with duplicated, late and reordered worker events

`dispatch` tracks jobs run by remote workers (see `README.md`). In production we see finished jobs reported twice, jobs completed by a worker that had already been replaced, progress going backwards, dead workers kept alive by redelivered messages, scrambled logs, and dashboards that change after a restart.

Please make the package follow all the rules at the top of `dispatch/tracker.py`.

Keep the public API: the names exported by `dispatch`, the method names, signatures and return types of `Tracker`, `replay.rebuild`'s signature and `Journal.entries()` returning the journal (the kinds of entry are yours to define). Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
