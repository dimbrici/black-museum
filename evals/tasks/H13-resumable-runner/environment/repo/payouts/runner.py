"""Run a batch: pay every item and email its receipt."""
from . import checkpoint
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
        journal = journal_for(self.state_dir, batch.batch_id)
        start = checkpoint.next_index(journal.records())
        statuses = {item.id: "done" for item in batch.items[:start]}
        for index, item in enumerate(batch.items[start:], start):
            statuses[item.id] = self._process(journal, batch.batch_id, index, item)
            if statuses[item.id] != "pending":
                checkpoint.mark(journal, index)
        return statuses

    def _process(self, journal, batch_id, index, item):
        try:
            payment = call_with_retries(
                lambda attempt: self.gateway.pay(
                    f"{batch_id}-{index}-{attempt}", item.account, item.amount_cents, item.id),
                self.max_attempts, self.sleep)
            journal.append({"event": "paid", "item": item.id, "amount_cents": payment.amount_cents,
                            "account": payment.account, "payment_id": payment.payment_id, "at": self.clock()})
            body = receipt_body(batch_id, item.id, payment.amount_cents, payment.payment_id)
            receipt = call_with_retries(
                lambda attempt: self.gateway.send_receipt(
                    f"{batch_id}-{index}-{attempt}-mail", item.email, item.id, body),
                self.max_attempts, self.sleep)
            journal.append({"event": "receipt_sent", "item": item.id, "message_id": receipt.message_id})
        except Declined as exc:
            journal.append({"event": "failed", "item": item.id, "reason": str(exc)})
            return "failed"
        except TRANSIENT:
            return "pending"
        return "done"
