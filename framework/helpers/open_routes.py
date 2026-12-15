#!/usr/bin/env python3
"""List the open packages and the route each one is on.

    open_routes.py <models.yaml> <repo>    print {"open": {"<ID>": "<route>"}, "why": {"<ID>": "<reason>"}}, exit 0

A package is open until its ledger file ends in INTEGRATED. A package whose route
cannot be worked out (bad package file, bad models.yaml) is listed as "unknown", so a
caller that only trusts low-risk never trusts it. The guard reads this to decide whether
the Orchestrator may edit and commit itself: it may only when every open package is
low-risk.
"""

import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import choose_route
import merge_package
import package_file

USAGE = "usage: open_routes.py <models.yaml> <repo>"


def last_state(ledger_path):
    try:
        with open(ledger_path, encoding="utf-8") as fh:
            secs = merge_package.sections(fh.read())
    except OSError:
        return None
    state = None
    for heading, _ in secs:
        state = merge_package.state_of(heading) or state
    return state


def open_routes(models_path, repo):
    ledger = os.path.join(repo, ".planning", "ledger")
    try:
        models = choose_route.load_models(models_path)
    except choose_route.RouteError:
        models = None
    routes, why = {}, {}
    for path in sorted(glob.glob(os.path.join(ledger, "*" + package_file.SUFFIX))):
        pkg_id = os.path.basename(path)[: -len(package_file.SUFFIX)]
        if last_state(os.path.join(ledger, f"{pkg_id}.md")) == "INTEGRATED":
            continue
        try:
            if models is None:
                raise choose_route.RouteError("models.yaml cannot be read")
            routes[pkg_id], why[pkg_id] = choose_route.choose(package_file.load(path), repo)
        except (package_file.PackageError, choose_route.RouteError, AttributeError, TypeError, KeyError) as exc:
            routes[pkg_id], why[pkg_id] = "unknown", f"the package or models.yaml cannot be read ({exc})"
    return routes, why


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(USAGE + "\n")
        return 2
    routes, why = open_routes(argv[0], os.path.abspath(argv[1]))
    print(json.dumps({"open": routes, "why": why}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
