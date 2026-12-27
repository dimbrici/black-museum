# Make reservations safe with retries, late messages and crashes

Our message queue delivers events late, twice or out of order, and the process is sometimes killed mid-operation. `stockroom` has to cope. Extend it as follows. `available + held + sold == received` must hold for every sku after every operation, and `audit(inventory)` must return `[]`.

## Operations (`Inventory`)

All keep their current signatures (every one accepts `now=`), with these rules. Repeating a call that already succeeded must change nothing and not raise. A call that raises changes nothing (except for releasing an overdue hold, below).

- `receive(sku, qty, *, receipt_id=None, now=None)`: a repeated `receipt_id` with the same sku and qty adds nothing; with a different sku or qty it raises `ConflictError`.
- `hold(rid, sku, qty, ttl)`: if `rid` already exists with the same sku, qty and ttl, return that reservation as it is now (whatever its status) and reserve nothing. With different ones raise `ConflictError`. A hold that failed with `InsufficientStock` leaves no trace and may be retried.
- `confirm(rid)`: held → confirmed. Already confirmed (also if since refunded): no change. Cancelled: `InvalidTransition`. Expired: `HoldExpired`. Unknown id: `NotFound`.
- `cancel(rid)`: held → cancelled. Already cancelled or expired: no change, return it. Confirmed or refunded: `InvalidTransition`. **Unknown id**: the cancel overtook its hold. Record `rid` as cancelled; a later `hold` with that id, whatever its arguments, returns the cancelled reservation and reserves nothing.
- `expire(*, now=None)` (new): release every held reservation that is due; return the sorted list of ids this call expired.
- `refund(rid, qty, refund_id, *, now=None)` (new): move `qty` sold units of a confirmed reservation back to available. Partial refunds add up; once all units are refunded the status is `"refunded"`. More than what is left, or a reservation that was never confirmed, raises `InvalidTransition`; an unknown `rid` raises `NotFound`. Refund ids are global: repeating one with the same `rid` and `qty` changes nothing, with different ones it raises `ConflictError`. `Reservation` gets an integer field `refunded` (units refunded so far).

Add `HoldExpired`, a subclass of `InvalidTransition`, exported from `stockroom`. The new status strings are `"expired"` and `"refunded"`.

## Expiry

A hold is due once `now >= expires_at`. From that moment it counts as released for **every** operation, query and report, whether or not `expire()` has run: its units are available, and `get` shows `"expired"`. Once an operation has recorded the release (`expire`, or a `confirm` that raised `HoldExpired`), it stays released even if a later call passes an earlier `now`.

## Crashes

The process may die at any file write (tests inject this with `Store(path, fault=...)`). After reopening the store the books must be consistent, and calling the same operation again must end in exactly the state an uninterrupted call would have produced.

## Replay (`replay_file`)

Columns stay `event_id,at,op,reservation_id,sku,qty,ttl`; ops are `receive`, `hold`, `confirm`, `cancel`, `refund` (new) and `expire` (new; needs only `event_id` and `at`).

- Rows may be out of order in the file. Apply them sorted by the number in `at` (ties keep file order), each as of that time (`now=at`).
- `event_id` identifies an event for good, across files and runs. For `receive` it is also the receipt id, for `refund` the refund id.
- A row whose `event_id` has already been processed, whether it was applied or rejected then, is skipped and counted in `duplicates`. So running a file again changes nothing.
- A row that raises, or is malformed (unknown op, missing or non-numeric value it needs), goes into `rejected` with its line number in the file (header is line 1) and `event_id`; the other rows still run. A row with an empty `event_id` is rejected.
- A missing column raises `ReplayError` before anything is applied.
- If a replay is killed, running the same file again must end in the same stock and reservations as a run that was never interrupted.

Standard library only. Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
