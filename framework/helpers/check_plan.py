#!/usr/bin/env python3
"""Check what code can check about a package before any code is written.

    check_plan.py <repo> <ID>    "check_plan: ok <id>" (exit 0); or each problem as
                                 "check_plan: <problem>" on stdout (exit 3);
                                 package errors on stderr (exit 2)

Owned and protected paths must sit in a directory that exists (a new file or
directory under an existing one is fine). Each check and regression_test command
must start with a program that exists; `make <target>` needs the target in the
Makefile when there is one. Spec references are checked elsewhere.
"""

import os
import re
import shlex
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import package_file

USAGE = "usage: check_plan.py <repo> <ID>"
VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def glob_dir(entry):
    """The directory part before the first segment holding '*' or '?'."""
    keep = []
    for seg in entry.split("/")[:-1]:
        if "*" in seg or "?" in seg:
            break
        keep.append(seg)
    return "/".join(keep)


def dir_problem(repo, entry):
    """None, or the directory that is missing for an owned path entry."""
    if "*" in entry or "?" in entry:
        d = glob_dir(entry)
    elif entry.endswith("/"):
        d = os.path.dirname(entry.rstrip("/"))
        if os.path.isdir(os.path.join(repo, entry)):
            return None
    else:
        d = os.path.dirname(entry)
    return None if os.path.isdir(os.path.join(repo, d)) else (d or ".")


def command_problems(repo, cmd):
    try:
        words = shlex.split(cmd)
    except ValueError as exc:
        return [f"check command `{cmd}`: cannot parse ({exc})"]
    while words and VAR_RE.match(words[0]):
        words.pop(0)
    if not words:
        return []
    prog = words[0]
    if "/" in prog:
        found = os.path.exists(os.path.join(repo, prog))
    else:
        found = shutil.which(prog) is not None
    if not found:
        return [f"check command `{cmd}`: {prog} not found"]
    makefile = os.path.join(repo, "Makefile")
    if prog == "make" and len(words) > 1 and not words[1].startswith("-") and os.path.isfile(makefile):
        with open(makefile, encoding="utf-8", errors="replace") as fh:
            if not re.search(rf"^{re.escape(words[1])}:", fh.read(), re.MULTILINE):
                return [f"make target {words[1]} not in Makefile"]
    return []


def problems(repo, pkg):
    out = []
    for p in pkg["owned_paths"]:
        d = dir_problem(repo, p)
        if d:
            out.append(f"owned path {p}: {d} does not exist")
    for p in pkg.get("protected_paths") or []:
        if "*" in p or "?" in p:
            d = dir_problem(repo, p)
            if d:
                out.append(f"protected path {p}: {d} does not exist")
        elif not os.path.exists(os.path.join(repo, p)):
            out.append(f"protected path {p} does not exist")
    cmds = list(pkg["checks"]) + [c["regression_test"] for c in pkg["contract"] if c.get("regression_test")]
    for cmd in cmds:
        out += command_problems(repo, cmd)
    return out


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id = os.path.abspath(argv[0]), argv[1]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"check_plan: {p}\n")
        return 2
    found = problems(repo, pkg)
    for p in found:
        print(f"check_plan: {p}")
    if found:
        return 3
    print(f"check_plan: ok {pkg['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
