# Send the receipt again when an email address was wrong
Suppliers complain that their receipt went to an old address. Operations correct the address in the batch file, but `run` sees that a receipt was sent and does nothing. Give them a call for this.

`Runner.resend_receipts(batch)` looks at every item of the batch and makes sure that the address now in the file has the receipt for that item. It returns `{item_id: status}`:

- `"sent"`: this call sent the receipt to the file's address
- `"unchanged"`: that address had already been sent this item's receipt, so nothing was sent
- `"unpaid"`: the item has not been paid, so there is nothing to confirm
- `"pending"`: the bank or mail service did not cooperate; call again later

An address never gets the receipt of the same item twice, however often and whenever the call is repeated. The text is that of the normal receipt and confirms the payment that was really made. Trouble with one item does not stop the others. The call never makes a payment. Duplicate item ids raise `ValueError`, as in `run`.

It must work for batches that were run before this change, too.

`run` keeps its behaviour: it does not send another receipt for an item that has one, whichever of the two calls sent it. The finance summary stays correct: `receipts` is the number of receipts that were sent for the batch, resent ones included.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
---
## Hard cases
1. **Situation:** A resent receipt went out but the answer was lost (timeout or crash), and the call is repeated more than a day later. **Must:** The receipt is found at the gateway for that reference and address, is recorded, and is not sent again. **Follows from:** "never gets the receipt of the same item twice, however often and whenever"; `gateway.py`: keys are forgotten after `key_ttl`, but references can be searched forever.
2. **Situation:** The first receipt was sent by a run before this change, so its `receipt_sent` record has no address. **Must:** The address is learned from the gateway's receipts: a corrected address gets a receipt, an unedited one is "unchanged". **Follows from:** "It must work for batches that were run before this change"; `report.py` docstring and `runner.py`: the record holds only `item` and `message_id`.
3. **Situation:** The amount or account in the file was edited together with the address, so the file no longer matches the payment made. **Must:** The receipt is still sent and states the amount and payment id of the real payment, not the file's amount. **Follows from:** "confirms the payment that was really made"; `models.py` and the README: the batch file can be edited after payment.
4. **Situation:** During `run` the first receipt went to the old address but timed out and was never recorded; the address is then corrected and `resend_receipts` is called. **Must:** Both receipts end up in the journal exactly once, so `summary` reports 2 receipts. **Follows from:** "`receipts` is the number of receipts that were sent for the batch"; once any `receipt_sent` record exists, `run` stops looking for others.
5. **Situation:** The bank made the payment but `run` ended as "pending" because of a timeout, so the journal has no `paid` record. **Must:** The payment is looked up at the gateway and the item gets its receipt, instead of being reported "unpaid". **Follows from:** "`"unpaid"`: the item has not been paid"; `runner.py` module docstring: whatever the journal does not know is asked of the gateway by reference.
6. **Situation:** The address is changed from A to B, resent, and then changed back to A. **Must:** Nothing is sent and the status is "unchanged", because all earlier receipts are considered and not only the first or latest one. **Follows from:** "that address had already been sent this item's receipt" and "An address never gets the receipt of the same item twice".
