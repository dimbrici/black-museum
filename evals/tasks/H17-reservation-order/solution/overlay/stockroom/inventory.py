"""The operations on stock. ``now`` defaults to the clock's current time."""
from .clock import SystemClock
from .errors import (ConflictError, HoldExpired, InsufficientStock,
                     InvalidTransition, NotFound)
from .models import (CANCELLED, CONFIRMED, EXPIRED, HELD, REFUNDED, Reservation,
                     Stock)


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

    def receive(self, sku, qty, *, receipt_id=None, now=None):
        """Add ``qty`` new units of ``sku``."""
        _positive("qty", qty)
        if receipt_id is not None:
            seen = self.store.recall("receipts", receipt_id)
            if seen is not None:
                if seen != [sku, qty]:
                    raise ConflictError(f"receipt {receipt_id} reused")
                return self.stock(sku, now=now)
        now = self._now(now)
        with self.store.batch():
            stock = self.store.stock(sku)
            stock.available += qty
            stock.received += qty
            self.store.put_stock(sku, stock)
            self._log("receive", sku, qty, None, now)
            if receipt_id is not None:
                self.store.remember("receipts", receipt_id, [sku, qty])
        return self.stock(sku, now=now)

    def _move(self, reservation, source, target, qty, kind, now):
        stock = self.store.stock(reservation.sku)
        setattr(stock, source, getattr(stock, source) - qty)
        setattr(stock, target, getattr(stock, target) + qty)
        self.store.put_stock(reservation.sku, stock)
        self.store.put_reservation(reservation)
        self._log(kind, reservation.sku, qty, reservation.rid, now)

    def _release(self, reservation, status, kind, now):
        reservation.status = status
        self._move(reservation, "held", "available", reservation.qty, kind, now)

    def _find(self, rid, now):
        """The stored reservation, its release recorded first if it is due."""
        reservation = self.store.reservation(rid)
        if reservation is not None and reservation.due(now):
            with self.store.batch():
                self._release(reservation, EXPIRED, "expire", now)
        return reservation

    def hold(self, rid, sku, qty, ttl, *, now=None):
        """Set ``qty`` units aside under the id ``rid`` for ``ttl`` seconds."""
        _positive("qty", qty)
        if ttl <= 0:
            raise ValueError("ttl must be positive")
        now = self._now(now)
        existing = self.store.reservation(rid)
        if existing is not None:
            tombstone = existing.sku is None
            if not tombstone and (existing.sku, existing.qty, existing.ttl) != (sku, qty, ttl):
                raise ConflictError(f"{rid} reused for a different hold")
            return self.get(rid, now=now)
        available = self.stock(sku, now=now).available
        if available < qty:
            raise InsufficientStock(f"{sku}: {available} available, {qty} wanted")
        with self.store.batch():
            for other in self.store.reservations():
                if other.sku == sku and other.due(now):
                    self._release(other, EXPIRED, "expire", now)
            reservation = Reservation(rid, sku, qty, ttl, HELD, now, now + ttl)
            self._move(reservation, "available", "held", qty, "hold", now)
        return reservation

    def confirm(self, rid, *, now=None):
        """The customer paid: the held units are sold."""
        now = self._now(now)
        reservation = self._find(rid, now)
        if reservation is None:
            raise NotFound(rid)
        if reservation.status in (CONFIRMED, REFUNDED):
            return reservation
        if reservation.status == EXPIRED:
            raise HoldExpired(f"{rid} expired")
        if reservation.status != HELD:
            raise InvalidTransition(f"{rid} is {reservation.status}")
        reservation.status = CONFIRMED
        with self.store.batch():
            self._move(reservation, "held", "sold", reservation.qty, "confirm", now)
        return reservation

    def cancel(self, rid, *, now=None):
        """Give the held units back."""
        now = self._now(now)
        reservation = self._find(rid, now)
        if reservation is None:
            reservation = Reservation(rid, None, 0, 0, CANCELLED, now, now)
            self.store.put_reservation(reservation)
            return reservation
        if reservation.status in (CANCELLED, EXPIRED):
            return reservation
        if reservation.status != HELD:
            raise InvalidTransition(f"{rid} is {reservation.status}")
        with self.store.batch():
            self._release(reservation, CANCELLED, "cancel", now)
        return reservation

    def expire(self, *, now=None):
        now = self._now(now)
        due = [r for r in self.store.reservations() if r.due(now)]
        if due:
            with self.store.batch():
                for reservation in due:
                    self._release(reservation, EXPIRED, "expire", now)
        return sorted(r.rid for r in due)

    def refund(self, rid, qty, refund_id, *, now=None):
        _positive("qty", qty)
        now = self._now(now)
        seen = self.store.recall("refunds", refund_id)
        if seen is not None:
            if seen != [rid, qty]:
                raise ConflictError(f"refund {refund_id} reused")
            return self.get(rid, now=now)
        reservation = self.store.reservation(rid)
        if reservation is None:
            raise NotFound(rid)
        if reservation.status != CONFIRMED or qty > reservation.qty - reservation.refunded:
            raise InvalidTransition(f"{rid}: cannot refund {qty}")
        reservation.refunded += qty
        if reservation.refunded == reservation.qty:
            reservation.status = REFUNDED
        with self.store.batch():
            self._move(reservation, "sold", "available", qty, "refund", now)
            self.store.remember("refunds", refund_id, [rid, qty])
        return reservation

    def get(self, rid, *, now=None):
        reservation = self.store.reservation(rid)
        if reservation is None:
            raise NotFound(rid)
        if reservation.due(self._now(now)):
            reservation.status = EXPIRED
        return reservation

    def stock(self, sku, *, now=None):
        """The counters for ``sku`` (all zero for a sku never received)."""
        now = self._now(now)
        stock = self.store.stock(sku)
        due = sum(r.qty for r in self.store.reservations() if r.sku == sku and r.due(now))
        return Stock(stock.available + due, stock.held - due, stock.sold, stock.received)
