# changekit

Applies a *change set* (several file operations) to a workspace directory, with
a journal so that an interrupted apply can be resumed.

    fs = FileSystem(root)
    Applier(fs).apply(ChangeSet("release-7", [Write("VERSION", "7\n")]))

The guarantees an apply must give are listed at the top of
`changekit/applier.py`. All file access goes through `changekit.fs.FileSystem`,
whose `fault` hook lets tests kill the process at any individual write.

Run the tests with `python -m pytest -q`.
