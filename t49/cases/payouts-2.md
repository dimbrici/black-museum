# Pay the difference when an amount was too low
When operations raise the amount of an item that has already been paid, `run` can only answer `"conflict"`. Add a way to pay the missing part.

`Runner.top_up(batch)` goes through all items of the edited batch and returns `{item_id: status}`:

- `"done"`: the supplier has had exactly the file's amount in total, and every top-up payment has its receipt
- `"unpaid"`: nothing has been paid for the item yet; it is left to `run`
- `"conflict"`: the account differs from the one that was paid, or more than the file's amount was paid; nothing is paid or sent
- `"failed"`: the bank declined the top-up; the next call asks again
- `"pending"`: the bank or mail service did not cooperate; call again later

If less than the file's amount was paid, to the same account, `top_up` pays exactly the difference and emails a receipt for it: the usual receipt text, with the amount and payment id of the top-up. One item's trouble does not stop the others. Duplicate item ids raise `ValueError`, as in `run`.

However often `top_up` is called, and whatever interrupted earlier calls, a supplier never gets more than the file's amount. An amount can be raised, topped up and raised again any number of times.

An item topped up to the file's amount is an item paid in full: `run` and `summary` treat it as such, with every payment and receipt counted in the summary.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** The bank carried out a top-up but the answer was lost (timeout or crash), and `top_up` is called again more than a day later. **Must:** The earlier top-up is found at the gateway and recorded, and nothing is paid a second time. **Follows from:** "whatever interrupted earlier calls, a supplier never gets more than the file's amount"; `gateway.py`: keys are forgotten after `key_ttl`, references are kept forever.
2. **Situation:** A top-up from 100 to 150 went through but was not recorded, and the file is raised to 200 before the next call. **Must:** The unrecorded 50 is noticed although the target amount is now different, and only another 50 is paid. **Follows from:** "pays exactly the difference" and "whatever interrupted earlier calls"; `runner.py` module docstring: what the journal does not know is asked of the gateway before anything is sent.
3. **Situation:** An amount is raised twice by the same step within one day, 100 to 150 and then 150 to 200. **Must:** Two separate top-ups of 50 reach the supplier, which means the second must not reuse the first one's idempotency key or be mistaken for it. **Follows from:** "raised, topped up and raised again any number of times"; `gateway.py`: a key seen in the last `key_ttl` seconds "does nothing and returns the first result".
4. **Situation:** `run` is called with the edited file after a successful top-up. **Must:** It returns "done" and pays and sends nothing, judging the item by the total of its payments and not by a single `paid` record. **Follows from:** "an item paid in full: `run` and `summary` treat it as such"; `Runner._process` keeps only the last record of each event and compares its amount with the file.
5. **Situation:** The top-up payment succeeds but its receipt cannot be sent, while the first payment's receipt went out long ago. **Must:** The call returns "pending", and the next call sends the top-up's own receipt instead of taking the first receipt for it. **Follows from:** "every top-up payment has its receipt"; the lookup in `Runner._process` accepts any receipt with the item's reference.
6. **Situation:** `run` had already recorded a `conflict` for the raised item before the top-up was made. **Must:** After the top-up `summary` no longer lists the item under `conflicts`. **Follows from:** "`run` and `summary` treat it as such"; `report.py` docstring: conflict means "the file disagrees with a payment made", which is no longer so, but it lists every item that ever had the record.
