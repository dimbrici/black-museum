#!/usr/bin/env python3
"""Reviewer family check: may the reviewer route review package <ID>?

    check_family.py <models.yaml> <repo> <ID> [<reviewer-role>]

A HIGH-risk package, or one that a check raised to the high-risk route, needs a
reviewer from a different model family than the executor. Each of the `implementation` and `reviewer` routes in models.yaml
carries a `family` string. The optional fourth argument names the reviewer role
to judge, default `reviewer`; orch_run passes `reviewer_backup` when the backup runs.
Other risks may share a family.

Exit 0 ok, 3 refused, 2 usage or package error.
"""

import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import choose_route
import package_file

USAGE = "usage: check_family.py <models.yaml> <repo> <ID> [<reviewer-role>]"


def _family(routes, role):
    entry = routes.get(role) if isinstance(routes, dict) else None
    value = entry.get("family") if isinstance(entry, dict) else None
    if isinstance(value, str) and value.strip():
        return value.strip().lower()
    return None


def main(argv):
    if len(argv) not in (3, 4):
        sys.stderr.write(USAGE + "\n")
        return 2
    models, repo, pkg_id = argv[0], os.path.abspath(argv[1]), argv[2]
    reviewer_role = argv[3].strip() if len(argv) == 4 else "reviewer"
    if not reviewer_role:
        sys.stderr.write(USAGE + "\n")
        return 2
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"check_family: {p}\n")
        return 2
    risk = pkg.get("risk")
    if not choose_route.needs_full_review(repo, pkg):
        print(f"check_family: ok (risk {risk}, same family allowed)")
        return 0
    try:
        with open(models, encoding="utf-8") as fh:
            routes = yaml.safe_load(fh)
    except (OSError, yaml.YAMLError) as exc:
        sys.stderr.write(f"check_family: cannot read {models}: {exc}\n")
        return 2
    executor = _family(routes, "implementation")
    reviewer = _family(routes, reviewer_role)
    if executor is None or reviewer is None:
        sys.stderr.write(
            "check_family: HIGH-risk review needs `family` on both the implementation "
            f"and {reviewer_role} routes in models.yaml\n"
        )
        return 3
    if executor == reviewer:
        sys.stderr.write(
            f"check_family: {reviewer_role} family {reviewer} equals the executor family {executor}: "
            f"a HIGH-risk review needs a different family; change the {reviewer_role} route in models.yaml\n"
        )
        return 3
    print(f"check_family: ok (risk HIGH, executor {executor}, reviewer {reviewer})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
