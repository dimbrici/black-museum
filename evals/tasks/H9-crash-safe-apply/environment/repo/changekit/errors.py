"""Exceptions."""


class ChangeError(Exception):
    """Base class."""


class PreconditionFailed(ChangeError):
    """An operation cannot be applied to the workspace as it is."""


class RecoveryConflict(ChangeError):
    """Files of an interrupted change set were edited by somebody else."""

    def __init__(self, paths):
        super().__init__("edited since the interruption: " + ", ".join(sorted(paths)))
        self.paths = sorted(paths)
