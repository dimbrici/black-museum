"""Nightly import from the company directory."""


def apply_snapshot(directory, snapshot):
    """Make the direct user members of each listed group exactly those listed.

    `snapshot` is {group: [user, ...]}. Missing users and groups are created,
    groups not listed are left alone, synced memberships do not expire.
    Returns the number of memberships added or removed.
    """
    changes = 0
    for group, users in snapshot.items():
        directory.add_group(group)
        for user in users:
            directory.add_user(user)
        before = directory._members[group]
        changes += len(set(before) ^ set(users))
        directory._members[group] = {user: None for user in users}
    return changes
