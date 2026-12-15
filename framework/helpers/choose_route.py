#!/usr/bin/env python3
"""Choose the delivery route for a package: low-risk, medium-risk or high-risk.

    choose_route.py <models.yaml> <repo> <ID>    print "<route> (<reason>)", exit 0;
                                                 any problem: "choose_route: <msg>" on stderr, exit 2

Rules, in order: risk HIGH -> high-risk; `plan` set -> high-risk; risk MEDIUM ->
medium-risk; risk LOW -> low-risk, unless the automatic gate (check_metrics.py) ever said
FAIL or UNMEASURED for the package ("gate_raised" in its checks file), which raises it to
medium-risk for good: a later pass does not lower it.
Size no longer picks the route: models.yaml is still read, but its `size` is ignored. A
package `route` can only raise the computed route.
"""

import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file

USAGE = "usage: choose_route.py <models.yaml> <repo> <ID>"
ROUTES = package_file.ROUTES


class RouteError(Exception):
    pass


def load_models(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except OSError as exc:
        raise RouteError(f"cannot read {path}: {exc.strerror}")
    except yaml.YAMLError as exc:
        raise RouteError(f"invalid YAML in {path}: {str(exc).splitlines()[0]}")


def _by_risk(pkg):
    if pkg["risk"] == "HIGH":
        return "high-risk", "risk tier HIGH"
    if pkg.get("plan"):
        return "high-risk", f"one of several packages in plan {pkg['plan']}"
    if pkg["risk"] == "MEDIUM":
        return "medium-risk", "risk tier MEDIUM"
    return "low-risk", "risk tier LOW"


def _gated(pkg, repo, route, reason):
    if route != "low-risk":
        return route, reason
    raised = checks_record.load(repo, pkg["id"]).get("gate_raised")
    result = raised.get("result") if isinstance(raised, dict) else None
    if result in ("FAIL", "UNMEASURED"):
        return "medium-risk", f"LOW work raised by the automatic gate: {result}"
    return route, reason


def choose(pkg, repo):
    """(route, reason) for the package, the gate record included."""
    route, reason = _gated(pkg, repo, *_by_risk(pkg))
    own = pkg.get("route")
    if own is None or own == route:
        return route, reason
    if ROUTES.index(own) > ROUTES.index(route):
        return own, f"raised by the package (computed {route}: {reason})"
    raise RouteError(
        f"package route {own} is below the computed {route} ({reason}); a route can only be raised"
    )


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(USAGE + "\n")
        return 2
    models, repo, pkg_id = argv[0], os.path.abspath(argv[1]), argv[2]
    try:
        load_models(models)
        pkg = package_file.load(package_file.find(repo, pkg_id))
        route, reason = choose(pkg, repo)
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"choose_route: {p}\n")
        return 2
    except RouteError as exc:
        sys.stderr.write(f"choose_route: {exc}\n")
        return 2
    print(f"{route} ({reason})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
