"""The bank and mail provider (an in-memory stand-in with the real one's rules).

This module describes an outside service: it is not ours to change.

* `pay` and `send_receipt` take an idempotency key. A call with a key the
  service has seen in the last `key_ttl` seconds does nothing and returns the
  first result; the same key with different arguments raises `KeyConflict`.
  After `key_ttl` seconds the key is forgotten and the call is carried out again.
* `reference` is our own label for a transaction. The service does not check it
  for uniqueness, but keeps it forever and can search by it.
* A call may raise `GatewayUnavailable` (nothing happened) or `GatewayTimeout`
  (no answer: it may or may not have happened). `Declined` means the service
  refuses this payment as it is; nothing happened.
"""
from dataclasses import dataclass


class GatewayError(Exception):
    pass


class GatewayUnavailable(GatewayError):
    pass


class GatewayTimeout(GatewayError):
    pass


class Declined(GatewayError):
    pass


class KeyConflict(GatewayError):
    pass


@dataclass(frozen=True)
class Payment:
    payment_id: str
    reference: str
    account: str
    amount_cents: int


@dataclass(frozen=True)
class Receipt:
    message_id: str
    reference: str
    email: str
    body: str


class Gateway:
    def __init__(self, clock, key_ttl=24 * 3600):
        self.clock = clock
        self.key_ttl = key_ttl
        self.payments = []
        self.receipts = []
        self.declined_accounts = set()
        self._keys = {}  # key -> (arguments, result, stored_at)

    def pay(self, key, account, amount_cents, reference):
        def act():
            if account in self.declined_accounts:
                raise Declined(f"account {account} refused")
            payment = Payment(f"pay_{len(self.payments) + 1}", reference, account, amount_cents)
            self.payments.append(payment)
            return payment

        return self._once(key, ("pay", account, amount_cents, reference), act)

    def send_receipt(self, key, email, reference, body):
        def act():
            receipt = Receipt(f"msg_{len(self.receipts) + 1}", reference, email, body)
            self.receipts.append(receipt)
            return receipt

        return self._once(key, ("receipt", email, reference, body), act)

    def find_payments(self, reference):
        return [p for p in self.payments if p.reference == reference]

    def find_receipts(self, reference):
        return [r for r in self.receipts if r.reference == reference]

    def _once(self, key, arguments, act):
        now = self.clock()
        seen = self._keys.get(key)
        if seen and now - seen[2] < self.key_ttl:
            if seen[0] != arguments:
                raise KeyConflict(key)
            return seen[1]
        result = act()
        self._keys[key] = (arguments, result, now)
        return result
