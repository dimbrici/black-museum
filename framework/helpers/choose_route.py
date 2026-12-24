#!/usr/bin/env python3
"""Choose the delivery route for a package: low-risk, medium-risk or high-risk.

    choose_route.py <models.yaml> <repo> <ID>    print "<route> (<reason>)", exit 0;
                                                 any problem: "choose_route: <msg>" on stderr, exit 2

Rules, in order: risk HIGH -> high-risk; `plan` set -> high-risk; risk MEDIUM ->
medium-risk; risk LOW -> low-risk. Shape metrics (check_metrics.py) are recorded, never
read here: they measure shape, not correctness, so they do not move a package.
Size no longer picks the route: models.yaml is still read, but its `size` is ignored. A
package `route` can only raise the computed route.

choose() is the route the package's own fields give. Two things can raise it: the
paths it may change, when it is opened, and a check on the finished change (change_checks.py).
raise_to() saves that in the check record, and current() is the route in force.
A raise stays for good, also when a later commit no longer has the finding.
"""

import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file
import risk_answers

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
    yes = risk_answers.why(pkg["risk_answers"]) if "risk_answers" in pkg else ""
    tier = f"risk tier {pkg['risk']}" + (f": {yes}" if yes else "")
    if pkg["risk"] == "HIGH":
        return "high-risk", tier
    if pkg.get("plan"):
        return "high-risk", f"one of several packages in plan {pkg['plan']}"
    if pkg["risk"] == "MEDIUM":
        return "medium-risk", tier
    return "low-risk", tier


def choose(pkg):
    """(route, reason) for the package."""
    route, reason = _by_risk(pkg)
    own = pkg.get("route")
    if own is None or own == route:
        return route, reason
    if ROUTES.index(own) > ROUTES.index(route):
        return own, f"raised by the package (computed {route}: {reason})"
    raise RouteError(
        f"package route {own} is below the computed {route} ({reason}); a route can only be raised"
    )


def raise_to(repo, pkg, route, why, commit):
    """Save that the paths or a check asked for `route`. An earlier raise to the same or a higher route stays."""
    earlier = checks_record.load(repo, pkg["id"]).get("raised")
    if earlier and ROUTES.index(earlier["route"]) >= ROUTES.index(route):
        return
    checks_record.record(repo, pkg["id"], "raised", route=route, why=why, commit=commit)


def current(repo, pkg):
    """(route, reason) the package is on now: where it started, or higher when its paths or a check raised it."""
    route, reason = choose(pkg)
    raised = checks_record.load(repo, pkg["id"]).get("raised")
    if not raised or ROUTES.index(raised["route"]) <= ROUTES.index(route):
        return route, reason
    return raised["route"], f"raised from {route} by {'; '.join(raised['why'])}"


def needs_full_review(repo, pkg):
    """HIGH risk, or its paths or a check ask for the high-risk route."""
    raised = checks_record.load(repo, pkg["id"]).get("raised")
    return pkg["risk"] == "HIGH" or bool(raised) and raised["route"] == "high-risk"


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(USAGE + "\n")
        return 2
    models, repo, pkg_id = argv[0], os.path.abspath(argv[1]), argv[2]
    try:
        load_models(models)
        pkg = package_file.load(package_file.find(repo, pkg_id))
        route, reason = current(repo, pkg)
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
