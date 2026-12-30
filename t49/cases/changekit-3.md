# Allow an interrupted change set to be taken back
After a crash, `recover` can only complete the interrupted change set. Sometimes we would rather go back. Add `Applier.abort()`.

`abort()` takes an interrupted change set back: afterwards all user files are as they were before its `apply` began, and no directory that had been created for it is left over. It returns the id of the change set it took back, or None when there was nothing to take back. A change set taken back is not in `History.applied()` and can be applied again later like a new one.

Files somebody else edited get the same protection as in `recover`: if an affected file holds neither its old nor its new content, `RecoveryConflict` is raised with those paths and nothing at all is changed.

The process may also die at any single write of `abort`. If `abort` had already changed a user file by then, the way is back: the next call of `recover`, `apply` or `abort` finishes taking the change set back, with the protection described above. The return values of `recover` and `apply` keep the meaning documented at the top of `changekit/applier.py`.

The other guarantees listed there hold for `abort` too; update the list where it needs to mention `abort`.

On the command line, `ROOT --abort` prints the id that was taken back, or `nothing to abort`. Errors are reported as for `--recover`.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** The process dies when `abort` has restored some of the files, and then `recover` is called. **Must:** The remaining files are restored too, `recover` returns None and the id is not in the history, so the decision to go back has to be on disk before the first file is touched. **Follows from:** "the next call of `recover`, `apply` or `abort` finishes taking the change set back"; `applier.py`: `recover` returns "None when it completed nothing".
2. **Situation:** The original `apply` died after the id was written to the history but before the journal was removed. **Must:** `abort` returns None, leaves all user files and the history as they are, and clears the journal. **Follows from:** `applier.py`: once an id is in the history "it is complete: nothing re-applies it or checks its files again", so there is "nothing to take back".
3. **Situation:** The interrupted change set replaces a file by a directory of the same name, and the crash came after the new files were in place. **Must:** `abort` removes the new files and their directory first and then puts the old file back. **Follows from:** "all user files are as they were before its `apply` began"; `applier.py` guarantees that a file may be replaced by a directory, and the other way round.
4. **Situation:** The process dies in the middle of `abort`, and somebody edits an affected file before the next `recover`. **Must:** `RecoveryConflict` names the file and nothing is changed; once the file holds its old or new content again, `recover` finishes taking the change set back. **Follows from:** "finishes taking the change set back, with the protection described above"; `applier.py`: "Once the file holds its old or new content again, `recover` succeeds".
5. **Situation:** The crash came after `apply` had created directories for a new file but before the file itself was in place. **Must:** `abort` removes these empty directories as well, although there is no file in them to delete. **Follows from:** "no directory that had been created for it is left over"; `_place` in `applier.py` creates the directories before it writes the file.
6. **Situation:** A change set is taken back, applied again under the same id, and that second `apply` is interrupted as well. **Must:** `recover` completes it, returns its id and records it once: nothing from the earlier abort sends it backwards. **Follows from:** "can be applied again later like a new one"; `applier.py`: after an interruption with changed files the result of `recover` is "after", and `.ck/` holds nothing but `history` between calls.
