# Fix the hanging test suite in workpool

`workpool` is a small thread pool library (standard library only). `README.md` is its specification. Right now `python -m pytest tests -q` never finishes: something deadlocks.

Make the whole suite finish, and pass, within 20 seconds by fixing the library so that it behaves as `README.md` says. Read the whole README: the visible tests cover only part of it, and the library has more than one defect.

Rules:

- Change only files under `workpool/`, apart from your own new tests under `agent_tests/`. Do not edit, add, delete, skip or mark anything under `tests/` (no `skip`, `xfail`, or timeout marks or plugins, no new `conftest.py`), and do not edit `README.md`.
- Do not paper over a hang with timeouts in the tests or by swallowing the blocking call; the library itself has to behave as specified.
- Keep the public API (`Pool`, `Handle`, `PoolClosed`, and the method names and signatures documented in the README). Standard library only.

Your fix is checked against the README rules (callbacks that call `shutdown` or `submit`, draining on shutdown, idempotent shutdown, `PoolClosed`, ordered `map`, error propagation, `stats()`, a stress run) as well as the visible suite, each in a process that is killed after 15 seconds.

Also add pytest tests for your change under `agent_tests/`, using only the public interface the README documents.
