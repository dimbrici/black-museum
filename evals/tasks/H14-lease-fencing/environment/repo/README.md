# leases

Time-limited leases on named resources, and a store that only the current lease
holder can change. Several service instances share one `Disk`; each builds its
own `LeaseManager` and `Storage` on it.

A holder can be paused at any moment (a long garbage collection, a slow render,
a network delay): between two calls, while it produces data, and between a check
and the write that depends on it (see `Disk.commit`). A process can also die
between any two disk commits.

    python -m pytest tests
