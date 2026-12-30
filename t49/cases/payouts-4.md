# Let operations cancel an item for good
Sometimes a payment must not go out after all, for example because the supplier's contract was ended. Deleting the row is not safe, because the row tends to come back with the next copy of the file. Add an explicit cancellation.

`Runner.cancel(batch_id, item_id, reason)` returns

- `"cancelled"`: the item is cancelled, now or by an earlier call
- `"paid"`: too late, the bank has already made the payment; nothing is cancelled and the item goes on as if `cancel` had not been called

The batch does not need to have been run before. A `batch_id` or `item_id` that no batch or item could have raises `ValueError`. If the service keeps failing after the runner's usual retries, its error is raised and the item is not cancelled.

A cancelled item is never paid by a later run and no receipt is sent for it; `run` returns the new status `"cancelled"` for it. Cancelling is final. For operations the item is settled, just as a paid one is: there is nothing left to do about it.

`summary` gets a new key `"cancelled"`, a sorted list of item ids. An item that was not paid is listed under at most one of `"failed"` and `"cancelled"`. The `summary` command prints the cancelled items the way it prints the failed ones.

The reason is kept in the batch's journal in the record of the cancellation, under the key `"reason"`.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** The bank made the payment but the run timed out or crashed before recording it, and operations then cancel the item. **Must:** The gateway is asked, the answer is "paid", nothing is cancelled, and the next run records the payment and sends the receipt. **Follows from:** "too late, the bank has already made the payment"; `runner.py` module docstring: what the journal does not know is asked of the gateway by reference.
2. **Situation:** A cancelled item appears in a later copy of the file with another amount or account. **Must:** It stays "cancelled" and is not paid. **Follows from:** "never paid by a later run" and "Cancelling is final"; the existing check for declined items in `Runner._process` lets an edited row be tried again, so copying it is wrong here.
3. **Situation:** The bank cannot be reached while the cancellation is being checked. **Must:** The gateway's error is raised with no cancellation left in the journal, so a later run pays the item normally and `summary` does not list it as cancelled. **Follows from:** "its error is raised and the item is not cancelled"; the journal is append-only, so a record written too early cannot be taken back.
4. **Situation:** All items of a batch are done or cancelled when it is run from the command line. **Must:** The `run` command exits with 0. **Follows from:** "settled, just as a paid one is: there is nothing left to do about it"; `cli.py` returns 1 for every status other than "done".
5. **Situation:** An item was declined by the bank in an earlier run and is cancelled afterwards. **Must:** `summary` lists it under `cancelled` and no longer under `failed`. **Follows from:** "listed under at most one of `"failed"` and `"cancelled"`" and "Cancelling is final"; `report.py` takes only paid items out of `failed`.
6. **Situation:** A batch with a cancelled item is run while the bank is unavailable. **Must:** The cancelled item is reported as "cancelled" and not as "pending", so it has to be recognised before the gateway is asked for payments. **Follows from:** "`run` returns the new status `"cancelled"` for it"; `Runner._process` calls `find_payments` first for every item without a `paid` record.
