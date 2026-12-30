"""Grants of named permissions to users and groups.

A subject is "user:<id>" or "group:<name>". A grant allows or denies one
permission; it may expire (it counts while the clock is before `expires_at`).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Grant:
    subject: str
    permission: str
    effect: str = "allow"
    expires_at: int | None = None


class AccessList:
    def __init__(self):
        self._grants = {}  # (subject, permission) -> Grant

    def grant(self, subject, permission, effect="allow", expires_at=None):
        """Set the one grant of `permission` for `subject`, replacing an earlier one."""
        kind, _, name = subject.partition(":")
        if kind not in ("user", "group") or not name:
            raise ValueError(f"bad subject {subject!r}")
        if effect not in ("allow", "deny"):
            raise ValueError(f"bad effect {effect!r}")
        self._grants[subject, permission] = Grant(subject, permission, effect, expires_at)

    def revoke(self, subject, permission):
        self._grants.pop((subject, permission), None)

    def grants(self):
        return list(self._grants.values())

    def revoke_all(self, subject):
        for key in [k for k in self._grants if k[0] == subject]:
            del self._grants[key]
