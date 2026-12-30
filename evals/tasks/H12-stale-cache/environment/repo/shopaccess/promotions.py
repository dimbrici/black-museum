"""Time-limited percentage discounts.

A promotion runs while starts_at <= clock < ends_at. It can be limited to the
members of a group (direct or indirect) and/or to a category (including its
subcategories). Promotions do not stack: the customer gets the best one.
"""
from dataclasses import dataclass

from .errors import UnknownName


@dataclass
class Promotion:
    id: str
    percent: int
    starts_at: int
    ends_at: int
    group: str | None = None
    category: str | None = None


class Promotions:
    def __init__(self):
        self._items = {}

    def add(self, promotion):
        if not 0 <= promotion.percent <= 100:
            raise ValueError("percent out of range")
        self._items[promotion.id] = promotion

    def get(self, promo_id):
        try:
            return self._items[promo_id]
        except KeyError:
            raise UnknownName(promo_id) from None

    def remove(self, promo_id):
        self.get(promo_id)
        del self._items[promo_id]

    def all(self):
        return list(self._items.values())
