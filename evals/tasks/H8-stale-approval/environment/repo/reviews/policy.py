"""Who has to approve what."""
from dataclasses import dataclass, field


@dataclass
class Policy:
    """Review requirements.

    ``min_approvals``: how many counting approvals every change needs.
    ``owners``: ``{path_prefix: {users}}``. For each file in a change, the
    longest matching prefix (if any) applies, and at least one counting
    approval must come from one of that prefix's owners.
    ``maintainers``: users who may dismiss a "changes requested" verdict.
    """
    min_approvals: int = 1
    owners: dict = field(default_factory=dict)
    maintainers: set = field(default_factory=set)

    def owner_prefix(self, path):
        matches = [p for p in self.owners if path.startswith(p)]
        return max(matches, key=len) if matches else None

    def required_prefixes(self, paths):
        found = {self.owner_prefix(p) for p in paths}
        found.discard(None)
        return sorted(found)

    def missing(self, paths, approvals):
        """Unmet requirements for ``paths`` given the counting approvers."""
        out = []
        if len(approvals) < self.min_approvals:
            out.append(f"needs {self.min_approvals} approval(s), has {len(approvals)}")
        for prefix in self.required_prefixes(paths):
            if not set(self.owners[prefix]) & set(approvals):
                out.append(f"needs an owner of {prefix!r}")
        return out
