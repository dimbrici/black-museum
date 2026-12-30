"""Exceptions raised by layercfg. Callers catch these types, so keep them stable."""


class ConfigError(Exception):
    """Base class of every error raised by this package."""


class ParseError(ConfigError):
    """A config file is missing, unreadable, not valid JSON or has the wrong shape.

    The message names the file.
    """


class TypeMismatchError(ConfigError, TypeError):
    """A value does not have the type the schema declares. The message names the key."""


class MissingKeyError(ConfigError, KeyError):
    """A required key has no value, or a key that has no value was asked for."""

    def __str__(self):
        return str(self.args[0]) if self.args else ""


class ProfileError(ConfigError):
    """An undefined profile was needed, or ``extends`` forms a cycle."""


class UnknownKeyError(ConfigError):
    """Strict mode: a layer sets a key that the schema does not declare."""
