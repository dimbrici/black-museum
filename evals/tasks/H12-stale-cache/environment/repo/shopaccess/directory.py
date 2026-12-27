"""Users, groups and who belongs to what.

A group contains users and other groups. A user belongs to a group directly, or
indirectly when they belong to a group nested anywhere inside it. A direct
membership may be temporary: it counts while the clock is before `expires_at`.
"""
from .errors import CycleError, UnknownName


class Directory:
    def __init__(self):
        self._users = {}      # user id -> active flag
        self._members = {}    # group -> {user id: expires_at or None}
        self._subgroups = {}  # group -> set of child groups

    # -- users -----------------------------------------------------------
    def add_user(self, user):
        self._users.setdefault(user, True)

    def remove_user(self, user):
        """Forget the user and every direct membership they had."""
        self._check_user(user)
        del self._users[user]
        for members in self._members.values():
            members.pop(user, None)

    def set_active(self, user, active):
        self._check_user(user)
        self._users[user] = bool(active)

    def has_user(self, user):
        return user in self._users

    def is_active(self, user):
        return self._users.get(user, False)

    # -- groups ----------------------------------------------------------
    def add_group(self, group):
        self._members.setdefault(group, {})
        self._subgroups.setdefault(group, set())

    def remove_group(self, group):
        """Delete the group with its memberships and its place in other groups."""
        self._check_group(group)
        del self._members[group]
        del self._subgroups[group]
        for children in self._subgroups.values():
            children.discard(group)

    def add_user_to_group(self, user, group, expires_at=None):
        """Add, or replace the expiry of, a direct membership."""
        self._check_user(user)
        self._check_group(group)
        self._members[group][user] = expires_at

    def remove_user_from_group(self, user, group):
        self._check_group(group)
        self._members[group].pop(user, None)

    def add_subgroup(self, parent, child):
        self._check_group(parent)
        self._check_group(child)
        if parent == child or parent in self._descendants(child):
            raise CycleError(f"{child} already contains {parent}")
        self._subgroups[parent].add(child)

    def remove_subgroup(self, parent, child):
        self._check_group(parent)
        self._subgroups[parent].discard(child)

    def groups(self):
        return sorted(self._members)

    def direct_members(self, group):
        """{user: expires_at} of the direct user members (a copy)."""
        self._check_group(group)
        return dict(self._members[group])

    def subgroups(self, group):
        self._check_group(group)
        return set(self._subgroups[group])

    def groups_of(self, user, now):
        """Every group the user belongs to at time `now`, directly or indirectly."""
        found = {g for g, members in self._members.items()
                 if user in members and (members[user] is None or now < members[user])}
        grew = True
        while grew:
            grew = False
            for parent, children in self._subgroups.items():
                if parent not in found and children & found:
                    found.add(parent)
                    grew = True
        return found

    def _descendants(self, group):
        seen, stack = set(), [group]
        while stack:
            for child in self._subgroups[stack.pop()]:
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        return seen

    def _check_user(self, user):
        if user not in self._users:
            raise UnknownName(user)

    def _check_group(self, group):
        if group not in self._members:
            raise UnknownName(group)
