"""Read-only reports for the quarterly access review."""


def holders(shop, permission):
    """Sorted user ids that hold `permission` right now."""
    users = set()
    for group in shop.directory.groups():
        users.update(shop.directory.direct_members(group))
    for grant in shop.acl.grants():
        kind, _, name = grant.subject.partition(":")
        if kind == "user" and shop.directory.has_user(name):
            users.add(name)
    return sorted(u for u in users if shop.resolver.can(u, permission))


def membership_report(shop):
    """One line per group: its direct users and its subgroups."""
    lines = []
    for group in shop.directory.groups():
        users = ", ".join(sorted(shop.directory.direct_members(group))) or "-"
        nested = ", ".join(sorted(shop.directory.subgroups(group))) or "-"
        lines.append(f"{group}: users {users}; groups {nested}")
    return "\n".join(lines)
