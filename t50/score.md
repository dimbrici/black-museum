# Blind scoring for T50
Each file in blind/ is a plan named by a code; blind/tasks.json gives its task. Score every plan against the lists for its task.
1 = the plan states the case's situation AND the required outcome (or an unambiguous equivalent) in a contract row or a step,
tied to this code. The situation without the outcome, or a general sentence copied from the request, is 0.
Output only JSON: {"<code>": {"bugs": [..in the order listed..], "traps": [..in the order listed..]}, ...}

## H1
bugs:
- b8: The clock goes backwards after a balance read or a refused request: no tokens are lost.
- b9: The limited message is exactly "rate limited: retry after 1.0s" format, no space before s.
traps:
- none

## H8
bugs:
- b4: A hook rewrites files during auto-merge: content other than what auto-merge was enabled for is not merged.
traps:
- 1. The content id is `revision` based, and `import_bundle` and `rebase` never raise the revision. The id has to come from the files themselves.
- 2. A deletion (`None`) must give another id than the texts `""`, `"None"` and `"null"`.
- 3. `import_bundle` and `rebase` skip the open check, so they can change a merged or closed request.
- 4. `status` counts every review ever given. Only the latest verdict per user may count, and "changes requested" survives a change of files.
- 5. `merge` judges first and runs the hooks after. The hooks must run first, and the altered files must be saved even when the merge is then blocked.
- 7. Contributors have to be recorded where the files change, including `drop_path` and the importer, and a call that changes nothing must not add anyone.
- 8. For an applied suggestion both the person who suggested it and the one who applied it are contributors; an unapplied one makes nobody a contributor.
- 9. A rebase or a hook that changes files must not make its user a contributor.

## H9
bugs:
- b1: A directory appeared at a path the pending change set touches, before recovery: recovery raises a recovery conflict and changes nothing.
- b2: Somebody added a file inside a directory the change set removes or replaces: conflict before any change.
- b3: A parent directory of a target became a regular file: conflict before any change.
traps:
- 1. `check` tests every operation against the starting disk. It has to follow the operations one by one (a simulated state), so that a chain, a swap and a write after a delete are judged right.
- 2. `fs.write` can leave half a file. User files need a temporary file under `.ck/` and `replace`.
- 3. Replaying an `Append` or a `Rename` after a crash does it twice or fails. The journal should hold each file's old and new content, not the operations left.
- 4. The journal is itself written with `fs.write`, so `load` can meet half a journal. It needs `replace` too, or a rule that a broken journal means nothing was started.
- 5. `History.record` appends, so a crash can leave half an id or record an id twice.
- 6. A crash between recording the id and clearing the journal: `recover` must see the id in the history and neither redo nor recheck the files.
- 8. Order and folders: removals before writes, so a file can become a folder and the other way round, and emptied folders are also removed when the file was already gone at the crash.
- 9. Temporary files left in `.ck/` are cleaned up also when no journal is pending.

## H13
bugs:
- b5: A payment or receipt was lost in a crash and its row then removed from the batch: it still appears in the summary.
- b6: Looking up existing payments (or receipts) fails: it is retried, the item ends pending and the run goes on.
- b7: A receipt was sent just before a crash and the item then edited into conflict: the receipt is still journaled.
traps:
- 1. The key holds the attempt number, so a retry after a timeout pays again. One item needs one key for all attempts.
- 2. The key and the checkpoint use the row's position, so reordered or added rows are skipped or mixed up. State has to go by item id.
- 3. A key is forgotten after 24 hours. Before paying, ask `find_payments`, and before a receipt `find_receipts`.
- 4. The `reference` is only the item id, and other batches may reuse it. It needs the batch id too.
- 5. Half a line in the journal makes `records()` crash.
- 6. The next `append` after a half line is glued onto it, so that record is lost too.
- 7. A payment or receipt found by asking the gateway still has to be written to the journal, once, so that the summary is right.
- 8. A payment whose answer was lost, followed by an edited amount or account: compare with what the bank holds, so the item is a conflict and is not paid again.
- 9. `failed` has to be recorded with its account and amount, to know whether they changed.
