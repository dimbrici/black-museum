#!/usr/bin/env python3
"""Merge an accepted package branch into its base, with every precondition checked.

    merge_package.py <repo> <ID> [--dry-run | --status]

--status changes nothing: it prints what steps 2 and 3 below would read, as one JSON object
(state, authorized, scope, head, missing, merged, review, route, reason, report, replaced_by),
for orch_run.
`missing` is the check the gate still refuses on (handoff, route, review or null); `merged` is
the commit of an earlier merge of the branch head, or null.

Run in the main tree. Steps, stopping at the first failure:
  1. load .planning/ledger/<ID>.package.yaml
  2. ledger <ID>.md: the last "## <STATE>" section must be ACCEPTED or
     AWAITING_INTEGRATION (INTEGRATED: say so, exit 0, change nothing), and a
     "## Merge authorized" section must hold the line "scope: <branch> -> <base>"
  3. the checks recorded a pass at the branch head (checks_record.py): the handoff
     check, and a PASS review when the route is medium or high risk
  4. repo is on <base> with a clean tree
  5. every file changed on the branch is owned and not protected
  6. run the checks (pre-merge)       [--dry-run stops before this]
  7. git merge --no-ff --no-commit    (conflict: abort)
  8. run the checks again; a check that passed before and fails now: abort
  9. commit "merge(<ID>): <branch> into <base>"

Exit codes: 0 merged or already integrated, 2 usage or package error, 3 not
authorized or a precondition failed, 4 conflict, 5 regression after merge.
Never pushes, resets or deletes branches.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import choose_route
import package_file

USAGE = "usage: merge_package.py <repo> <ID> [--dry-run | --status]"
STATES = ["PLANNING", "READY", "AUTHORIZED", "IMPLEMENTING", "READY_FOR_REVIEW", "REVIEWING", "ACCEPTED", "AWAITING_INTEGRATION", "INTEGRATED", "BLOCKED", "ESCALATED"]
MERGEABLE = ("ACCEPTED", "AWAITING_INTEGRATION")


def fail(code, message):
    sys.stderr.write(f"merge_package: {message}\n")
    raise SystemExit(code)


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=False)


def sections(text):
    """(heading, body) pairs for each '## ' section."""
    out = []
    for line in text.splitlines():
        if line.startswith("## "):
            out.append((line[3:].strip(), []))
        elif out:
            out[-1][1].append(line)
    return out


def state_of(heading):
    for s in STATES:
        if heading == s or heading.startswith(s + " "):
            return s
    return None


def ledger_path(repo, pkg):
    return os.path.join(repo, ".planning", "ledger", f"{pkg['id']}.md")


def ledger_state_and_auth(repo, pkg):
    """The last recorded state, whether this merge is authorized, and the scope line that says so."""
    try:
        with open(ledger_path(repo, pkg), encoding="utf-8") as fh:
            secs = sections(fh.read())
    except OSError:
        secs = []
    state = None
    for heading, _ in secs:
        s = state_of(heading)
        if s:
            state = s
    scope = f"scope: {pkg['branch']} -> {pkg['base']}"
    authorized = any(
        heading.startswith("Merge authorized") and any(l.strip() == scope for l in body)
        for heading, body in secs
    )
    return state, authorized, scope


def route_of(repo, pkg):
    models = os.path.join(repo, ".planning", "orch", "roles", "models.yaml")
    choose_route.load_models(models)
    return choose_route.choose(pkg)


def missing_check(repo, pkg, head):
    """The first check the merge still lacks at `head`, as (kind, why), else (None, None)."""
    if not checks_record.current(repo, pkg["id"], "handoff", head):
        return "handoff", (f"no handoff check recorded at {pkg['branch']} head {head[:7]}: "
                           "run orch_run, which runs it (a later commit makes the record stale)")
    try:
        route, reason = route_of(repo, pkg)
    except choose_route.RouteError as exc:
        return "route", f"cannot tell the route, so cannot tell whether a review is needed: {exc}"
    if route != "low-risk":
        review = checks_record.current(repo, pkg["id"], "review", head)
        if not review or review.get("result") != "PASS":
            return "review", (f"route is {route} ({reason}) and no PASS review is recorded at head {head[:7]}: "
                              "run orch_run, which starts the review")
    return None, None


def merged_commit(repo, pkg, head):
    """The commit this script made when it merged `head` into the base, or None."""
    subject = f"merge({pkg['id']}): {pkg['branch']} into {pkg['base']}"
    res = git(repo, "log", pkg["base"], "--merges", "--fixed-strings", f"--grep={subject}", "--format=%H %P")
    for line in res.stdout.splitlines():
        sha, *parents = line.split()
        if head in parents[1:]:
            return sha
    return None


def status(repo, pkg):
    """What the merge would find in Git, the ledger and the check records. Changes nothing."""
    state, authorized, scope = ledger_state_and_auth(repo, pkg)
    head = checks_record.branch_head(repo, pkg["branch"])
    review = checks_record.current(repo, pkg["id"], "review", head) if head else None
    try:
        route, reason = route_of(repo, pkg)
    except choose_route.RouteError as exc:
        route, reason = None, str(exc)
    return {
        "state": state,
        "authorized": authorized,
        "scope": scope.removeprefix("scope: "),
        "head": head,
        "missing": missing_check(repo, pkg, head)[0] if head else "handoff",
        "merged": merged_commit(repo, pkg, head) if head else None,
        "review": review.get("result") if review else None,
        "route": route,
        "reason": reason,
        "report": pkg["report"],
        "replaced_by": package_file.replaced_by(repo, pkg["id"]),
    }


def gate(repo, pkg):
    """Refuse unless the checks themselves recorded a pass at the branch head: the handoff
    check always, and a PASS review when the route has a reviewer. Returns a problem or None."""
    head = checks_record.branch_head(repo, pkg["branch"])
    if head is None:
        return f"branch {pkg['branch']} does not exist"
    return missing_check(repo, pkg, head)[1]


def dirty(repo, unstaged_only=False):
    """True when the tree has changes outside .planning/ (or git cannot tell)."""
    if unstaged_only:
        res = git(repo, "diff", "--name-only", *package_file.STATUS_PATHSPEC)
        extra = git(repo, "ls-files", "--others", "--exclude-standard", *package_file.STATUS_PATHSPEC)
        return res.returncode != 0 or extra.returncode != 0 or bool(res.stdout.strip() or extra.stdout.strip())
    res = git(repo, "status", "--porcelain", *package_file.STATUS_PATHSPEC)
    return res.returncode != 0 or bool(res.stdout.strip())


def run_checks(repo, checks):
    codes = {}
    for cmd in checks:
        codes[cmd] = subprocess.run(["bash", "-c", cmd], cwd=repo, capture_output=True, check=False).returncode
    return codes


def main(argv):
    flags = {a for a in argv if a.startswith("--")}
    pos = [a for a in argv if not a.startswith("--")]
    if len(pos) != 2 or flags - {"--dry-run", "--status"} or len(flags) > 1:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id, dry = os.path.abspath(pos[0]), pos[1], "--dry-run" in flags
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"merge_package: {p}\n")
        return 2
    if "--status" in flags:
        print(json.dumps(status(repo, pkg)))
        return 0
    base, branch = pkg["base"], pkg["branch"]

    if not os.path.isfile(ledger_path(repo, pkg)):
        fail(3, f"not authorized: no ledger file {ledger_path(repo, pkg)}")
    state, authorized, scope = ledger_state_and_auth(repo, pkg)
    if state == "INTEGRATED":
        print(f"merge_package: {pkg_id} already integrated")
        return 0
    if state not in MERGEABLE:
        fail(3, f"not authorized: ledger state is {state or 'unknown'}, need ACCEPTED or AWAITING_INTEGRATION")
    newer = package_file.replaced_by(repo, pkg_id)
    if newer:
        fail(3, f"{pkg_id} was replaced by {newer}")
    if not authorized:
        fail(3, f"not authorized: no '## Merge authorized' section with '{scope}'")

    problem = gate(repo, pkg)
    if problem:
        fail(3, f"not ready to merge: {problem}")

    cur = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if cur != base:
        fail(3, f"main tree is on branch {cur}, need {base}")
    if dirty(repo):
        fail(3, "main tree is not clean")

    if git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode != 0:
        fail(3, f"branch {branch} does not exist")
    diff = git(repo, "diff", "--name-only", f"{base}...{branch}")
    if diff.returncode != 0:
        fail(3, f"cannot diff {base}...{branch}")
    files = [l for l in diff.stdout.splitlines() if l]
    protected = pkg.get("protected_paths") or []
    bad = [f for f in files if not package_file.owns(pkg["owned_paths"], f) or package_file.owns(protected, f)]
    if bad:
        fail(3, "files outside the package contract: " + ", ".join(bad))
    if not files:
        fail(3, f"{branch} changes nothing relative to {base}")

    if dry:
        print(f"merge_package: dry run for {pkg_id}: would merge {branch} into {base} ({len(files)} file(s))")
        print("  would run checks before and after: " + "; ".join(pkg["checks"]))
        print(f"  would commit: merge({pkg_id}): {branch} into {base}")
        return 0

    pre = run_checks(repo, pkg["checks"])
    # A check that writes files would mix its output into the merge commit.
    if dirty(repo):
        fail(3, "the checks changed the tree before the merge; make them leave it clean")
    merge = git(repo, "merge", "--no-ff", "--no-commit", branch)
    if merge.returncode != 0:
        conflicted = [l for l in git(repo, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() if l]
        git(repo, "merge", "--abort")
        if conflicted:
            fail(4, f"CONFLICT {pkg_id}: {', '.join(conflicted)} -- hand back to the executor")
        fail(3, f"git merge failed: {(merge.stderr or merge.stdout).strip()}")

    post = run_checks(repo, pkg["checks"])
    if dirty(repo, unstaged_only=True):
        git(repo, "merge", "--abort")
        fail(3, "the checks changed the tree after the merge; merge aborted, make them leave it clean")
    for cmd in pkg["checks"]:
        if pre[cmd] == 0 and post[cmd] != 0:
            git(repo, "merge", "--abort")
            fail(5, f"regression after merge: check passed before and fails now: {cmd}")
    for cmd in pkg["checks"]:
        if pre[cmd] != 0 and post[cmd] != 0:
            sys.stderr.write(f"merge_package: warning: check failed before and after the merge: {cmd}\n")

    done = git(repo, "commit", "--no-edit", "-m", f"merge({pkg_id}): {branch} into {base}")
    if done.returncode != 0:
        git(repo, "merge", "--abort")
        fail(3, f"commit failed: {(done.stderr or done.stdout).strip()}")
    sha = git(repo, "rev-parse", "HEAD").stdout.strip()
    print(f"MERGED: {pkg_id} COMMIT={sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
