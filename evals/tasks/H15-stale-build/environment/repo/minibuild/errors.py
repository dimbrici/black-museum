"""Exceptions."""


class BuildError(Exception):
    """A target could not be built."""


class IncludeError(BuildError):
    """An include is missing or includes itself."""


class ConfigError(Exception):
    """The build file is wrong. Nothing is changed when this is raised."""
