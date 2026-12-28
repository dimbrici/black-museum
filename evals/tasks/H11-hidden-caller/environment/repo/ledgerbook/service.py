"""The operations on the ledger. Every change is saved at once."""
from datetime import date

from . import pricing
from .models import Invoice, Payment
from .money import exponent, round_money


class LedgerError(ValueError):
    pass


class Ledger:
    def __init__(self, store):
        self.store = store
        self._invoices = store.load()

    # -- reading ---------------------------------------------------------
    def get(self, number):
        try:
            return self._invoices[number]
        except KeyError:
            raise LedgerError(f"no invoice {number}") from None

    def invoices(self):
        return [self._invoices[k] for k in sorted(self._invoices)]

    # -- changing --------------------------------------------------------
    def create_invoice(self, customer, currency, lines, issued, due):
        exponent(currency)
        date.fromisoformat(issued)
        date.fromisoformat(due)
        if not lines:
            raise LedgerError("an invoice needs at least one line")
        for line in lines:
            if line.quantity < 1:
                raise LedgerError("quantity must be at least 1")
            if not 0 <= line.discount_pct <= 100 or line.tax_rate < 0:
                raise LedgerError("bad percentage")
        total = pricing.invoice_total(lines, currency)
        if total < 0:
            raise LedgerError("total must not be negative")
        number = f"INV-{len(self._invoices) + 1:04d}"
        inv = Invoice(number, customer, currency, issued, due, list(lines), total)
        if total == 0:
            inv.status = "paid"
        self._invoices[number] = inv
        self.store.save(self._invoices)
        return inv

    def record_payment(self, number, amount, date_, reference):
        """Apply a payment. Repeating a reference already on the invoice does nothing."""
        inv = self.get(number)
        if any(p.reference == reference for p in inv.payments):
            return inv
        date.fromisoformat(date_)
        if inv.status == "void":
            raise LedgerError("invoice is void")
        if amount <= 0:
            raise LedgerError("payment must be positive")
        if round_money(amount - inv.balance, inv.currency) > 0:
            raise LedgerError("payment exceeds balance")
        inv.payments.append(Payment(reference, amount, date_))
        if round_money(inv.balance, inv.currency) <= 0:
            inv.status = "paid"
        self.store.save(self._invoices)
        return inv

    def void(self, number):
        inv = self.get(number)
        if inv.payments:
            raise LedgerError("cannot void an invoice with payments")
        inv.status = "void"
        self.store.save(self._invoices)
        return inv
