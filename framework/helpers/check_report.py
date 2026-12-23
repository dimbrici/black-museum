#!/usr/bin/env python3
"""Handoff check: is package <ID> ready for review?

    check_report.py <repo> <ID> [--re-review] [--no-agent]
    check_report.py <repo> <ID> --staged

Prints one line per check, "ok|FAIL <name>: <detail>", then "check_report: ready"
(exit 0) or "check_report: not ready (<n> failed)" (exit 1). Exit 2 for usage
or package-file errors.

--staged is the correctness floor for the Orchestrator's fast track: the staged changes in the
main tree, as a throwaway commit on HEAD, against HEAD, with package <ID>'s rules. It refuses
(exit 2) a package whose route is not low-risk. It runs the listed checks that apply to a staged
change (see below), among them the package battery. Commands run in a `git archive` export, so
they see only committed or staged files: nothing untracked or ignored (installed dependencies,
build output). It ends "check_report: staged change passes" (exit 0) or "check_report: staged
change fails (<n> failed)" (exit 1), and records the result as "gate" (PASS or FAIL, with the
tree sha as its commit) in .planning/ledger/fast-track.checks.json, which the guard reads before
a fast-track commit. Nothing staged: "check_report: nothing staged" (exit 2).

On "ready" it records the branch head in .planning/ledger/<ID>.checks.json (checks_record.py),
which merge_package.py requires.

Checks:
  result    report exists and is non-empty; `<report>.result.json` (written by
            the session when the worker stopped) has kind="implementation" and outcome="ready"; no
            BLOCKED / NOT IMPLEMENTED in the report text (case-sensitive)
  commit    branch has commits not on base, and the result's head_sha matches
            the branch head (full sha or a prefix of at least 7 characters)
  clean     the package worktree (or the repo) has no uncommitted or untracked files
  agent     unless --no-agent or no executor: `herdr agent get <executor>` says
            idle/done, or agent_not_found. HERDR_BIN overrides the herdr binary.
  re-review (only with --re-review) the report has an "Addressed findings" heading
            line (any level of #, case-insensitive)

These ask whether the work is finished, and always run. The checks on the change itself (owned
paths, secrets, weakened tests, ...) come from the editable list, .planning/orch/roles/checks.yaml:
change_checks.py describes the list and each check. Checks the list leaves out are named in a
"note checks off" line. A finding of a check that may raise prints "raise <route> by <name>: <detail>".
On "ready" the raise is saved (choose_route.py); with --staged it fails, because the fast track is
only for low-risk work. A mistake in the list, or a refusing check that cannot run, is exit 2.
"""

import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import change_checks
import check_metrics
import checks_record
import choose_route
import package_file

USAGE = "usage: check_report.py <repo> <ID> [--re-review] [--no-agent] | check_report.py <repo> <ID> --staged"
BANNED = ("BLOCKED", "NOT IMPLEMENTED")
MIN_SHA = 7


def abs_dir(repo, path):
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(repo, path))


def check_result(pkg, report_text, worker_result, result_err):
    if report_text is None:
        return False, f"report not found: {pkg['report']}"
    if not report_text.strip():
        return False, "report is empty"
    if worker_result is None:
        return False, result_err or f"result file not found for {pkg['report']}"
    if worker_result.get("kind") != "implementation":
        return False, f"result kind is '{worker_result.get('kind')}', expected 'implementation'"
    outcome = worker_result.get("outcome")
    if outcome != "ready":
        reason = worker_result.get("reason")
        extra = f" ({reason})" if isinstance(reason, str) and reason.strip() else ""
        return False, f"result outcome is '{outcome}', not 'ready'{extra}"
    for word in BANNED:
        if word in report_text:
            return False, f"report contains '{word}'"
    return True, "implementation result is ready"


def check_commit(pkg, repo, worker_result):
    base, branch = pkg["base"], pkg["branch"]
    head = change_checks.git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}")
    if head.returncode != 0:
        return False, f"branch {branch} does not exist"
    count = change_checks.git(repo, "rev-list", "--count", f"{base}..{branch}")
    if count.returncode != 0:
        return False, f"cannot compare {base}..{branch}"
    if int(count.stdout.strip()) == 0:
        return False, f"{branch} has no commits beyond {base}"
    sha = head.stdout.strip()
    given = worker_result.get("head_sha") if isinstance(worker_result, dict) else None
    if not isinstance(given, str) or not given.strip():
        return False, f"result does not name the head {sha[:MIN_SHA]}"
    given = given.strip()
    if len(given) < MIN_SHA:
        return False, f"result head_sha '{given}' is shorter than {MIN_SHA} characters"
    if not sha.startswith(given):
        return False, f"result head_sha {given[:MIN_SHA]} does not match branch head {sha[:MIN_SHA]}"
    return True, f"{branch} at {sha[:MIN_SHA]}, matched by result"


def check_clean(wt):
    res = change_checks.git(wt, "status", "--porcelain", *package_file.STATUS_PATHSPEC)
    if res.returncode != 0:
        return False, f"git status failed in {wt}"
    if res.stdout.strip():
        n = len(res.stdout.splitlines())
        return False, f"{n} uncommitted path(s) in {wt}"
    return True, "no uncommitted changes"


def check_agent(name):
    herdr = os.environ.get("HERDR_BIN", "herdr")
    try:
        res = subprocess.run([herdr, "agent", "get", name], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"herdr not usable: {exc}"

    def parse(text):
        try:
            return json.loads(text)
        except ValueError:
            return None

    if res.returncode == 0:
        agent = ((parse(res.stdout) or {}).get("result") or {}).get("agent") if isinstance(parse(res.stdout), dict) else None
        if not isinstance(agent, dict):
            return False, f"herdr printed no agent: {(res.stdout or res.stderr).strip() or '(no output)'}"
        status = agent.get("agent_status")
        if status in ("idle", "done"):
            return True, f"{name} is {status}"
        return False, f"{name} is {status}"
    for text in (res.stderr, res.stdout):
        obj = parse(text)
        if isinstance(obj, dict) and (obj.get("error") or {}).get("code") == "agent_not_found":
            return True, f"{name} is gone"
    return False, f"herdr agent get exited {res.returncode}: {(res.stderr or res.stdout).strip() or '(no output)'}"


def check_re_review(report_text):
    if report_text and re.search(r"^#+\s*addressed findings\b", report_text, re.IGNORECASE | re.MULTILINE):
        return True, "Addressed findings section present"
    return False, "report has no 'Addressed findings' heading"


def print_results(results):
    for name, (ok, detail) in results:
        print(f"{'ok' if ok else 'FAIL'} {name}: {detail}")
    return sum(not ok for _, (ok, _) in results)


def print_found(found):
    """Print what the deciding checks found; returns how many of them refuse."""
    for f in found:
        said = "ok" if f.ok else "FAIL" if f.then == "refuse" else f"{f.then} by"
        print(f"{said} {f.name}: {f.detail}")
    return sum(not f.ok and f.then == "refuse" for f in found)


def print_off(listed):
    off = change_checks.switched_off(listed)
    if off:
        print("note checks off: " + ", ".join(off))


def print_notes(notes):
    for name, detail in notes:
        print(f"note {name}: {detail}")


def main_staged(pkg, repo, listed):
    try:
        route = choose_route.choose(pkg)[0]
    except choose_route.RouteError as exc:
        print(f"check_report: {exc}")
        return 2
    if route != "low-risk":
        print(f"check_report: package {pkg['id']} is on the {route} route; the fast track takes only low-risk work")
        return 2
    head, commit, tree = check_metrics.staged_commit(repo)
    if head is None:
        print(f"check_report: {commit}")
        return 2
    change = change_checks.Change(dict(pkg, base=head, branch=commit), repo, staged=(head, commit, tree))
    found = change_checks.deciding(listed, change)
    print_off(listed)
    # The fast track is the low-risk route, so a change that needs more than that cannot use it.
    failed = print_found(found) + sum(not f.ok and f.then != "refuse" for f in found)
    if failed:
        findings = [f"{f.name}: {f.detail}" for f in found if not f.ok]
        checks_record.record(repo, check_metrics.TREE_ID, "gate", commit=tree, result="FAIL", findings=findings)
        print(f"check_report: staged change fails ({failed} failed)")
        return 1
    # Notes first: if they are cut off, no PASS is left behind for the guard to trust.
    notes = change_checks.notes(listed, change)
    checks_record.record(repo, check_metrics.TREE_ID, "gate", commit=tree, result="PASS", findings=[])
    print_notes(notes)
    print("check_report: staged change passes")
    return 0


def main(argv):
    flags = {a for a in argv if a.startswith("--")}
    pos = [a for a in argv if not a.startswith("--")]
    allowed = {"--staged"} if "--staged" in flags else {"--re-review", "--no-agent"}
    if len(pos) != 2 or flags - allowed:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id = os.path.abspath(pos[0]), pos[1]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"check_report: {p}\n")
        return 2
    try:
        listed = change_checks.load(repo)
    except change_checks.ListError as exc:
        sys.stderr.write(f"check_report: {change_checks.LIST_RELATIVE}: {exc}\n")
        return 2
    try:
        if "--staged" in flags:
            return main_staged(pkg, repo, listed)
        return main_handoff(pkg, repo, listed, flags)
    except change_checks.CannotRun as exc:
        sys.stderr.write(f"check_report: {exc}\n")
        return 2


def main_handoff(pkg, repo, listed, flags):
    report_path = abs_dir(repo, pkg["report"])
    try:
        with open(report_path, encoding="utf-8") as fh:
            report_text = fh.read()
    except OSError:
        report_text = None
    worker_result, result_err = checks_record.read_worker_result(report_path)
    wt = abs_dir(repo, pkg["worktree"]) if pkg.get("worktree") else repo

    results = [
        ("result", check_result(pkg, report_text, worker_result, result_err)),
        ("commit", check_commit(pkg, repo, worker_result)),
        ("clean", check_clean(wt)),
    ]
    if "--no-agent" not in flags and pkg.get("executor"):
        results.append(("agent", check_agent(pkg["executor"])))
    if "--re-review" in flags:
        results.append(("re-review", check_re_review(report_text)))
    change = change_checks.Change(pkg, repo, report_text)
    found = change_checks.deciding(listed, change)

    print_off(listed)
    failed = print_results(results) + print_found(found)
    if failed:
        print(f"check_report: not ready ({failed} failed)")
        return 1
    # Notes first: if they are cut off, no handoff record is left behind for the merge to trust.
    notes = change_checks.notes(listed, change)
    head = checks_record.branch_head(repo, pkg["branch"])
    route, why = change_checks.raised(found)
    if head:
        if route:
            choose_route.raise_to(repo, pkg, route, why, head)
        for_reviewer = [f"{f.name}: {f.detail}" for f in found if not f.ok]
        for_reviewer += [f"{name}: {detail}" for name, detail in notes]
        checks_record.record(repo, pkg["id"], "handoff", commit=head, notes=for_reviewer)
    print_notes(notes)
    print("check_report: ready")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
