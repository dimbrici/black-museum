class ShopError(Exception):
    pass


class UnknownName(ShopError, KeyError):
    """A user, group, product or category that does not exist."""


class CycleError(ShopError):
    """A group or category would end up inside itself."""


class NotAllowed(ShopError):
    pass
