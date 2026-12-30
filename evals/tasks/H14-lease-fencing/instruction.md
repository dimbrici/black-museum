# Stop paused lease holders from changing data

`leases` hands out time-limited leases with fencing tokens (`LeaseManager`) and stores data that only the current holder may change (`Storage`). Several service instances share one `Disk`. In production a worker that was paused for longer than its lease woke up and **overwrote and deleted data belonging to the worker that had taken over**. We have also seen the same fencing token handed out twice, and dead leases coming back to life.

Make the package keep the promises written in its README and docstrings, without changing the public API. In short:

- A stale holder (expired, released or superseded) must be refused everywhere: by the manager and by every way of changing stored data, including for the code in this package that already uses them. It does not matter when the pause happened.
- A holder whose lease is current and live must not be refused, also when it renewed and still uses an older `Lease` object for the same token.
- Fencing tokens never repeat or go down, whatever is released, restarted or crashed, and however many managers share the disk.
- At most one live lease per resource, also when two managers act at the same time.
- A process can die between any two disk commits; a new process on the same disk must carry on correctly.

The `Disk` class (including its `delay` hook and `crash_after`) models the real disk and its failures; our tests use both to force pauses and crashes. Keep doing all writes through `Disk.commit` (or `write`/`delete`). Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
