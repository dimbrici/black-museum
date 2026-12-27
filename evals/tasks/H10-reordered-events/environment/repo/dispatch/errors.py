"""Exceptions."""


class DispatchError(Exception):
    """Base class."""


class UnknownJob(DispatchError):
    """No job with that id."""


class InvalidState(DispatchError):
    """The job is not in a state that allows the operation."""
