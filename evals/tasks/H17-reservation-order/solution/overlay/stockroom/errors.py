"""Exceptions raised by stockroom."""


class StockroomError(Exception):
    """Base class."""


class NotFound(StockroomError):
    """No reservation with that id."""


class InsufficientStock(StockroomError):
    """Not enough available units."""


class InvalidTransition(StockroomError):
    """The reservation is in a state that does not allow the operation."""


class HoldExpired(InvalidTransition):
    """The hold ran out before it was confirmed."""


class ConflictError(StockroomError):
    """An id was reused for a different request."""


class ReplayError(StockroomError):
    """A replay file cannot be read at all."""
