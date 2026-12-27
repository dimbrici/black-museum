"""Wires the pieces together."""
from .acl import AccessList
from .admin import Admin
from .catalog import Catalog
from .directory import Directory
from .promotions import Promotions
from .resolver import Resolver


class Shop:
    def __init__(self, clock):
        self.clock = clock
        self.directory = Directory()
        self.acl = AccessList()
        self.catalog = Catalog()
        self.promotions = Promotions()
        self.resolver = Resolver(self.directory, self.acl, self.catalog, self.promotions, clock)
        self.admin = Admin(self.directory, self.acl, self.catalog, self.promotions, self.resolver)
