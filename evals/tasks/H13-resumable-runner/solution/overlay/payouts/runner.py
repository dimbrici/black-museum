"""Run a batch: pay every item and email its receipt.

The journal says what is known to have happened. Whatever it does not know is
asked of the gateway, by reference, before anything is sent: a key alone is not
enough, because the gateway forgets keys.
"""
from .gateway import Declined
from .journal import journal_for
from .retry import TRANSIENT, call_with_retries
from .templates import receipt_body


class Runner:
    def __init__(self, gateway, state_dir, clock, sleep, max_attempts=3):
        self.gateway = gateway
        self.state_dir = state_dir
        self.clock = clock
        self.sleep = sleep
        self.max_attempts = max_attempts

    def run(self, batch):
        """Returns {item_id: status} for every item of the batch.

        "done"     paid and receipt sent
        "failed"   the bank declined the payment
        "pending"  the bank or mail service did not cooperate; run again later
        "conflict" the file no longer matches the payment already made
        """
        if len({item.id for item in batch.items}) != len(batch.items):
            raise ValueError("duplicate item id")
        journal = journal_for(self.state_dir, batch.batch_id)
        statuses = {}
        for item in batch.items:
            try:
                statuses[item.id] = self._process(journal, batch.batch_id, item)
            except TRANSIENT:
                statuses[item.id] = "pending"
        return statuses

    def _retry(self, call):
        return call_with_retries(lambda attempt: call(), self.max_attempts, self.sleep)

    def _process(self, journal, batch_id, item):
        records = [r for r in journal.records() if r.get("item") == item.id]
        seen = {r["event"]: r for r in records}
        reference = f"{batch_id}/{item.id}"
        wanted = (item.account, item.amount_cents)

        paid = seen.get("paid")
        if paid is None:
            found = self._retry(lambda: self.gateway.find_payments(reference))
            if found:
                paid = self._record_paid(journal, item, found[0])
        if paid is None:
            failed = seen.get("failed")
            if failed and (failed["account"], failed["amount_cents"]) == wanted:
                return "failed"
            try:
                payment = self._retry(lambda: self.gateway.pay(
                    f"pay:{reference}:{item.account}:{item.amount_cents}",
                    item.account, item.amount_cents, reference))
            except Declined as exc:
                journal.append({"event": "failed", "item": item.id, "account": item.account,
                                "amount_cents": item.amount_cents, "reason": str(exc)})
                return "failed"
            paid = self._record_paid(journal, item, payment)

        if (paid["account"], paid["amount_cents"]) != wanted:
            if "conflict" not in seen:
                journal.append({"event": "conflict", "item": item.id})
            if "receipt_sent" not in seen:
                self._note_receipt(journal, item, reference)
            return "conflict"
        if "receipt_sent" in seen:
            return "done"

        sent = self._retry(lambda: self.gateway.find_receipts(reference))
        if sent:
            receipt = sent[0]
        else:
            body = receipt_body(batch_id, item.id, paid["amount_cents"], paid["payment_id"])
            receipt = self._retry(lambda: self.gateway.send_receipt(
                f"mail:{reference}:{item.email}", item.email, reference, body))
        journal.append({"event": "receipt_sent", "item": item.id, "message_id": receipt.message_id})
        return "done"

    def _note_receipt(self, journal, item, reference):
        """A receipt may have gone out just before a crash: the report must still count it."""
        try:
            sent = self._retry(lambda: self.gateway.find_receipts(reference))
        except TRANSIENT:
            return  # a later run looks again
        if sent:
            journal.append({"event": "receipt_sent", "item": item.id, "message_id": sent[0].message_id})

    def _record_paid(self, journal, item, payment):
        record = {"event": "paid", "item": item.id, "amount_cents": payment.amount_cents,
                  "account": payment.account, "payment_id": payment.payment_id, "at": self.clock()}
        journal.append(record)
        return record
