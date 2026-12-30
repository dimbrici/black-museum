# dispatch

Tracks jobs run by remote workers. The dispatcher assigns a job to a worker
(an *attempt*), the worker reports back with events, and the tracker keeps the
job's state, log and billable usage.

The network between workers and dispatcher is unreliable: events can arrive
more than once, late, in any order, and from a worker that has since been
replaced. The rules the tracker must follow are at the top of
`dispatch/tracker.py`.

Every operation is written to a journal, from which `dispatch.replay.rebuild`
restores a tracker after a restart.

Run the tests with `python -m pytest -q`.
