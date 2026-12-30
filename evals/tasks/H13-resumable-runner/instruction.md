# Make payout batches safe to rerun

Last month a crashed run paid some suppliers twice and others not at all. Make `payouts.runner.Runner.run` safe: **for every item, the supplier is paid exactly once and gets exactly one receipt, however often the batch is run and wherever a run is interrupted.**

A run can die at any moment: before or after any gateway call, before, during or after any `Journal.append` (which may then leave half a line). The rerun may happen seconds or weeks later (see the key lifetime in `payouts/gateway.py`), and by then the batch file may have been edited. The gateway may also fail as documented in `gateway.py`.

Rules (item statuses are those in the `run` docstring):

- Item ids identify items: rows may be reordered, added or removed between runs. Different batches may reuse item ids, and those are different payments. A file with the same item id twice raises `ValueError` before anything is sent.
- Account and amount may be corrected as long as no money has left for that item: the current values are paid. Once it has been paid, an item whose account or amount no longer matches that payment is `"conflict"`: it is recorded, and nothing further is sent for it. The email address may be corrected until the receipt is sent.
- A declined item is `"failed"` and is not tried again unless its account or amount has changed.
- `GatewayUnavailable` and `GatewayTimeout` are retried, at most `max_attempts` calls of the same operation per item per run, waiting through the injected `sleep`. When they run out the item is `"pending"` and the run goes on with the next item.
- `report.summary` must be right after any of this, once a run has completed: each payment the bank made and each receipt sent appears exactly once, a payment whose answer was lost included. It keeps reading the journal as its docstring describes.

Keep the constructor and `run` signatures, keep the journal in `<state_dir>/<batch_id>.journal` written through `Journal.append`, and do not change `gateway.py`. Runs of one batch never overlap. Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
