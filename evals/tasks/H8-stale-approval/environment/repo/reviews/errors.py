"""Exceptions raised by the review service."""


class ReviewError(Exception):
    """Base class for all errors in this package."""


class NotFound(ReviewError):
    """No change request (or suggestion) with that id."""


class InvalidState(ReviewError):
    """The change request is merged or closed and cannot be modified."""


class NotAllowed(ReviewError):
    """The user may not perform this action."""


class MergeBlocked(ReviewError):
    """The review requirements are not met."""

    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


class Conflict(ReviewError):
    """The target branch and the change disagree about a file."""

    def __init__(self, paths):
        super().__init__("conflicting paths: " + ", ".join(sorted(paths)))
        self.paths = sorted(paths)
