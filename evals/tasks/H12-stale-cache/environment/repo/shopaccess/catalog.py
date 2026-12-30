"""Products (prices in cents) in a tree of categories."""
from dataclasses import dataclass

from .errors import CycleError, UnknownName


@dataclass
class Category:
    name: str
    parent: str | None = None


@dataclass
class Product:
    sku: str
    price: int
    category: str


class Catalog:
    def __init__(self):
        self._categories = {}
        self._products = {}

    def add_category(self, name, parent=None):
        if parent is not None:
            self.category(parent)
        self._categories[name] = Category(name, parent)

    def category(self, name):
        try:
            return self._categories[name]
        except KeyError:
            raise UnknownName(name) from None

    def add_product(self, sku, price, category):
        self.category(category)
        if price < 0:
            raise ValueError("price must not be negative")
        self._products[sku] = Product(sku, price, category)

    def product(self, sku):
        try:
            return self._products[sku]
        except KeyError:
            raise UnknownName(sku) from None

    def products(self):
        return [self._products[k] for k in sorted(self._products)]

    def set_price(self, sku, price):
        if price < 0:
            raise ValueError("price must not be negative")
        self.product(sku).price = price

    def path(self, name):
        """The category and all its ancestors, nearest first."""
        out = []
        while name is not None:
            if name in out:
                raise CycleError(name)
            out.append(name)
            name = self.category(name).parent
        return out
