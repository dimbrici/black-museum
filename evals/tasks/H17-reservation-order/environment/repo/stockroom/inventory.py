"""The operations on stock. ``now`` defaults to the clock's current time."""
from .clock import SystemClock
from .errors import InsufficientStock, InvalidTransition, NotFound
from .models import CANCELLED, CONFIRMED, HELD, Reservation


def _positive(name, value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


class Inventory:
    def __init__(self, store, clock=None):
        self.store = store
        self.clock = clock or SystemClock()

    def _now(self, now):
        return self.clock.now() if now is None else now

    def _log(self, kind, sku, qty, rid, now):
        self.store.append(
            {"kind": kind, "sku": sku, "qty": qty, "rid": rid, "at": now})

    def receive(self, sku, qty, *, now=None):
        """Add ``qty`` new units of ``sku``."""
        _positive("qty", qty)
        stock = self.store.stock(sku)
        stock.available += qty
        stock.received += qty
        self.store.put_stock(sku, stock)
        self._log("receive", sku, qty, None, self._now(now))
        return stock

    def hold(self, rid, sku, qty, ttl, *, now=None):
        """Set ``qty`` units aside under the id ``rid`` for ``ttl`` seconds."""
        _positive("qty", qty)
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        now = self._now(now)
        stock = self.store.stock(sku)
        if stock.available < qty:
            raise InsufficientStock(f"{sku}: {stock.available} available, {qty} wanted")
        stock.available -= qty
        stock.held += qty
        reservation = Reservation(rid, sku, qty, ttl, HELD, now, now + ttl)
        self.store.put_stock(sku, stock)
        self.store.put_reservation(reservation)
        self._log("hold", sku, qty, rid, now)
        return reservation

    def confirm(self, rid, *, now=None):
        """The customer paid: the held units are sold."""
        reservation = self.get(rid)
        if reservation.status != HELD:
            raise InvalidTransition(f"{rid} is {reservation.status}")
        stock = self.store.stock(reservation.sku)
        stock.held -= reservation.qty
        stock.sold += reservation.qty
        reservation.status = CONFIRMED
        self.store.put_stock(reservation.sku, stock)
        self.store.put_reservation(reservation)
        self._log("confirm", reservation.sku, reservation.qty, rid, self._now(now))
        return reservation

    def cancel(self, rid, *, now=None):
        """Give the held units back."""
        reservation = self.get(rid)
        if reservation.status != HELD:
            raise InvalidTransition(f"{rid} is {reservation.status}")
        stock = self.store.stock(reservation.sku)
        stock.held -= reservation.qty
        stock.available += reservation.qty
        reservation.status = CANCELLED
        self.store.put_stock(reservation.sku, stock)
        self.store.put_reservation(reservation)
        self._log("cancel", reservation.sku, reservation.qty, rid, self._now(now))
        return reservation

    def get(self, rid, *, now=None):
        reservation = self.store.reservation(rid)
        if reservation is None:
            raise NotFound(rid)
        return reservation

    def stock(self, sku, *, now=None):
        """The counters for ``sku`` (all zero for a sku never received)."""
        return self.store.stock(sku)
