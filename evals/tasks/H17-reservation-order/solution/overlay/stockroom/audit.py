"""Cross-check the three records the store keeps: stock, reservations, ledger.

``audit(inventory)`` returns a list of problems. It is empty whenever the books
are consistent; the nightly job pages someone when it is not.
"""
from .models import HELD, Stock


def stock_from_ledger(ledger):
    """Rebuild every sku's counters from the ledger alone."""
    totals = {}
    for entry in ledger:
        if entry["sku"] is None:
            continue
        stock = totals.setdefault(entry["sku"], Stock())
        kind, qty = entry["kind"], entry["qty"]
        if kind == "receive":
            stock.received += qty
            stock.available += qty
        elif kind == "hold":
            stock.available -= qty
            stock.held += qty
        elif kind == "confirm":
            stock.held -= qty
            stock.sold += qty
        elif kind == "refund":
            stock.sold -= qty
            stock.available += qty
        elif kind in ("cancel", "expire"):
            stock.held -= qty
            stock.available += qty
    return totals


def audit(inventory):
    store = inventory.store
    problems = []
    rebuilt = stock_from_ledger(store.ledger())
    held = {}
    for reservation in store.reservations():
        if reservation.status == HELD:
            held[reservation.sku] = held.get(reservation.sku, 0) + reservation.qty
    for sku, stock in store.stock_rows():
        if not stock.balanced():
            problems.append(f"{sku}: counters do not add up to received")
        if min(stock.available, stock.held, stock.sold) < 0:
            problems.append(f"{sku}: negative counter")
        if stock.held != held.get(sku, 0):
            problems.append(f"{sku}: held differs from the open reservations")
        if rebuilt.get(sku, Stock()) != stock:
            problems.append(f"{sku}: stock differs from the ledger")
    return problems
