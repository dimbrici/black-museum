#!/usr/bin/env python3
"""Choose the delivery route for a package: low-risk, medium-risk or high-risk.

    choose_route.py <models.yaml> <repo> <ID>    print "<route> (<reason>)", exit 0;
                                                 any problem: "choose_route: <msg>" on stderr, exit 2

Rules, in order: risk HIGH -> high-risk; `plan` set -> high-risk; risk MEDIUM ->
medium-risk; risk LOW on a `size: small` implementation model -> medium-risk;
otherwise low-risk. The implementation route in models.yaml must say `size: small`
or `size: large` (checked only for LOW work without a plan). A package `route` can
only raise the computed route.
"""

import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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


def _size(models):
    entry = models.get("implementation") if isinstance(models, dict) else None
    size = entry.get("size") if isinstance(entry, dict) else None
    if size not in ("small", "large"):
        raise RouteError("models.yaml: the implementation route needs size: small or size: large")
    return size


def _computed(pkg, models):
    if pkg["risk"] == "HIGH":
        return "high-risk", "risk tier HIGH"
    if pkg.get("plan"):
        return "high-risk", f"one of several packages in plan {pkg['plan']}"
    if pkg["risk"] == "MEDIUM":
        return "medium-risk", "risk tier MEDIUM"
    if _size(models) == "small":
        return "medium-risk", "LOW work on a small implementation model"
    return "low-risk", "risk tier LOW on a large implementation model"


def choose(pkg, models):
    route, reason = _computed(pkg, models)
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
        pkg = package_file.load(package_file.find(repo, pkg_id))
        route, reason = choose(pkg, load_models(models))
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
