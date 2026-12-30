# Fix stale outputs in minibuild

`minibuild` is our small incremental build tool. People no longer trust it: after deleting or renaming a source the old output is still there (and gets released), changing a command's arguments or adding an include file that should now win does nothing, and after a build was killed half way only deleting everything by hand helps.

Make the package keep the promises in its README and docstrings (the guarantees at the top of `minibuild/builder.py` in particular), without changing the public API or the build file format. That applies to everything in the package that relies on the build: what `plan()` reports, what `outputs()` lists, and the tools built on them.

`MemoryFS.crash_after` models the process dying; our tests use it at every point of a build. Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
