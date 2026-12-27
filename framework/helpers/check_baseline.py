#!/usr/bin/env python3
"""Refactor check: did package <ID> keep behaviour and improve its metric?

    check_baseline.py <repo> <ID>

For a package with a `refactor` block, exports the base rev and the branch head
(git archive, temp dirs removed afterwards) and runs the same commands in each
(bash -c, 600s limit per command). Prints one line per check, "ok|FAIL <name>:
<detail>", then "check_baseline: behaviour kept, metric improved" (exit 0) or
"check_baseline: not kept (<n> failed)" (exit 1). Exit 2 for usage errors,
package-file errors, or a package with no `refactor` block.

Checks:
  battery   every command in `checks` passes on base and on head; a failing base
            command means the base is red and behaviour cannot be compared
  golden    (only when `golden` is given) each golden command prints the same
            stdout and exits with the same code on base and head
  metric    the `measure` command's last non-empty stdout line is a number on
            both sides, and the head's is strictly better per `direction`
            (lower by default)

check(pkg, repo) returns (ok, one-line detail) for change_checks. export_tree and
run_in are shared with change_checks; run_full, measure and exit_text with open_package.
"""

import math
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import package_file

USAGE = "usage: check_baseline.py <repo> <ID>"
RUN_TIMEOUT = 600


def export_tree(repo, rev, dest):
    arc = subprocess.run(["git", "-C", repo, "archive", rev], capture_output=True, check=False)
    if arc.returncode != 0:
        return False
    tar = subprocess.run(["tar", "-x", "-C", dest], input=arc.stdout, capture_output=True, check=False)
    return tar.returncode == 0


def run_full(cmd, cwd, env=None):
    """Run cmd with bash in cwd: (exit code, stdout bytes, stderr bytes); the code is None on timeout. env replaces the environment when given."""
    try:
        res = subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True, check=False, timeout=RUN_TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        return None, b"", b""
    return res.returncode, res.stdout, res.stderr


def run_in(cmd, cwd):
    """run_full without stderr: (exit code, stdout bytes)."""
    return run_full(cmd, cwd)[:2]


def measure(cmd, tree):
    """(value, None), or (None, why there is no number)."""
    code, out = run_in(cmd, tree)
    if code is None:
        return None, "timed out"
    if code != 0:
        return None, f"exits {code}"
    lines = [l for l in out.decode("utf-8", "replace").splitlines() if l.strip()]
    try:
        value = float(lines[-1])
    except (IndexError, ValueError):
        return None, "last output line is not a number"
    if not math.isfinite(value):
        return None, "last output line is not a finite number"
    return value, None


def _run_side(pkg, repo, rev):
    """Every command of the package run once in an export of rev; None if it cannot be exported."""
    ref = pkg["refactor"]
    tree = tempfile.mkdtemp(prefix="baseline-")
    try:
        if not export_tree(repo, rev, tree):
            return None
        return {
            "battery": [(cmd, run_in(cmd, tree)[0]) for cmd in pkg["checks"]],
            "golden": [(cmd, *run_in(cmd, tree)) for cmd in ref.get("golden", [])],
            "measure": measure(ref["measure"], tree),
        }
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def _first_red(rows):
    return next(((cmd, code) for cmd, code in rows if code != 0), None)


def exit_text(code):
    return "times out" if code is None else f"exits {code}"


def _battery(base, head):
    red = _first_red(base["battery"])
    if red:
        return False, f"base is red: `{red[0]}` {exit_text(red[1])}; behaviour cannot be compared"
    red = _first_red(head["battery"])
    if red:
        return False, f"head fails: `{red[0]}` {exit_text(red[1])}"
    return True, f"{len(base['battery'])} command(s) pass on base and head"


def _golden(base, head):
    differ = [b[0] for b, h in zip(base["golden"], head["golden"]) if b[1:] != h[1:]]
    if differ:
        return False, "output or exit code differs: " + ", ".join(f"`{c}`" for c in differ)
    return True, f"{len(base['golden'])} command(s) identical on base and head"


def _num(value):
    return str(int(value)) if value == int(value) else str(value)


def _metric(ref, base, head):
    name, way = ref["metric"], ref.get("direction", "lower")
    sides = (("base", base["measure"]), ("head", head["measure"]))
    bad = [f"cannot measure on {side}: {why}" for side, (value, why) in sides if value is None]
    if bad:
        return False, f"{name}: " + "; ".join(bad)
    before, after = base["measure"][0], head["measure"][0]
    better = after < before if way == "lower" else after > before
    return better, f"{name}: {_num(before)} -> {_num(after)} ({way} is better)"


def results(pkg, repo):
    """[(name, ok, detail)] for the package's refactor block."""
    sides = [_run_side(pkg, repo, rev) for rev in (pkg["base"], pkg["branch"])]
    for rev, side in zip((pkg["base"], pkg["branch"]), sides):
        if side is None:
            return [("battery", False, f"cannot export {rev}")]
    base, head = sides
    rows = [("battery", *_battery(base, head))]
    if pkg["refactor"].get("golden"):
        rows.append(("golden", *_golden(base, head)))
    rows.append(("metric", *_metric(pkg["refactor"], base, head)))
    return rows


def check(pkg, repo):
    rows = results(pkg, repo)
    return all(ok for _, ok, _ in rows), "; ".join(f"{name}: {detail}" for name, _, detail in rows)


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id = os.path.abspath(argv[0]), argv[1]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"check_baseline: {p}\n")
        return 2
    if "refactor" not in pkg:
        sys.stderr.write(f"check_baseline: package {pkg_id} has no refactor block\n")
        return 2
    rows = results(pkg, repo)
    for name, ok, detail in rows:
        print(f"{'ok' if ok else 'FAIL'} {name}: {detail}")
    failed = sum(not ok for _, ok, _ in rows)
    if failed:
        print(f"check_baseline: not kept ({failed} failed)")
        return 1
    print("check_baseline: behaviour kept, metric improved")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
