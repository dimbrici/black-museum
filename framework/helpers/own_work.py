#!/usr/bin/env python3
"""Hand in the work that the caller did itself (the Orchestrator, or a client agent through
`bm next`), the way a worker hands in its own; and bring the base into any package's worktree.

    own_work.py <repo> <ID> <shown>     commit, write the report and its result file
    own_work.py <repo> <ID> --take-base bring the base into the worktree, conflicts included

<shown> is a JSON object that says how each claim was shown: one non-empty entry per contract id,
and one per spec reference, named as in the package. A key "doubt" may hold an open doubt, and
after a failed review "fixed" says what was done about each finding. A missing or
unknown entry is refused before anything is committed. The rest of the report is facts read from Git.

The work becomes ONE commit on the package branch: when the checks send it back and it is handed
in again, the commit is made anew from the base. So nothing that a check refused, such as a
secret, stays in the history that is merged.

The report goes to the package's `report`, with `<report>.result.json` beside it, exactly as a
worker's does; check_report.py then judges both alike. Prints {"commit": "<sha>"}, or
{"merging": <bool>, "refused": <Git's words or null>} for --take-base: whether the base is in the
worktree now, not committed yet. Without either, the branch held all of it already. Any problem:
"own_work: <problem>" on stderr, exit 1 when the work has to change and exit 2 when this could
not run.
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file
from change_checks import git

USAGE = "usage: own_work.py <repo> <ID> <shown json> | own_work.py <repo> <ID> --take-base"
MARKER = re.compile(r"^(<{7}|>{7}) ", re.MULTILINE)
DOUBT = "doubt"
FIXED = "fixed"


class Refuse(Exception):
    """The work, or what was said about it, has to change first."""


class CannotRun(Exception):
    pass


def folder(repo, pkg):
    return os.path.join(repo, pkg["worktree"]) if pkg.get("worktree") else None


def must(cwd, *args):
    res = git(cwd, *args)
    if res.returncode != 0:
        raise CannotRun(f"git {args[0]} failed: {(res.stderr or res.stdout).strip()}")
    return res.stdout.strip()


def _merging(tree):
    return git(tree, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0


def _refuse_markers(tree):
    left = []
    for name in must(tree, "diff", "--name-only", "-z", "HEAD").split("\0"):
        path = os.path.join(tree, name)
        if name and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                if MARKER.search(fh.read()):
                    left.append(name)
    if left:
        raise Refuse("a conflict marker is left in " + ", ".join(left))


def commit_message(pkg):
    """In the Conventional Commits form, which a hook of the repository may ask for."""
    fixes = any(row.get("regression_test") for row in pkg["contract"])
    kind = "refactor" if "refactor" in pkg else "fix" if fixes else "feat"
    return f"{kind}({pkg['id']}): {' '.join(pkg['objective'].split())}"


def commit(repo, pkg, squash=True):
    """Commit what the worktree holds, by default as the package's one commit. Returns the branch head."""
    tree = folder(repo, pkg)
    if not tree or not os.path.isdir(tree):
        return checks_record.branch_head(repo, pkg["branch"])
    must(tree, "add", "-A", *package_file.STATUS_PATHSPEC)
    merging = _merging(tree)
    if merging:
        _refuse_markers(tree)
        must(tree, "commit", "-q", "--no-edit")
    if merging or git(tree, "diff", "--cached", "--quiet").returncode != 0:
        if squash:
            # Back to where the branch left the base, or last took it in; the files stay as they are.
            must(tree, "reset", "-q", "--soft", must(tree, "merge-base", pkg["base"], "HEAD"))
        if git(tree, "diff", "--cached", "--quiet").returncode != 0:
            must(tree, "commit", "-q", "-m", commit_message(pkg))
    return must(tree, "rev-parse", "HEAD")


def wanted(pkg):
    return [row["id"] for row in pkg["contract"]] + list(pkg.get("specs") or [])


def check_shown(pkg, shown):
    if not isinstance(shown, dict):
        raise Refuse("shown must say, for each claim, how it was shown")
    want = wanted(pkg)
    missing = [k for k in want if not isinstance(shown.get(k), str) or not shown[k].strip()]
    unknown = sorted(set(shown) - set(want) - {DOUBT, FIXED})
    problems = []
    if missing:
        problems.append("shown does not say how these were shown: " + ", ".join(missing))
    if unknown:
        problems.append(f"the package has no {', '.join(unknown)}")
    if problems:
        raise Refuse("; ".join(problems))


def report_text(pkg, shown, head, files):
    claims = {row["id"]: row["claim"] for row in pkg["contract"]}
    lines = [f"# {pkg['id']}: {' '.join(pkg['objective'].split())}", "",
             f"Done without a worker, commit {head} on {pkg['branch']}.", "", "## Claims", ""]
    lines += [f"- {cid} ({' '.join(claim.split())}): {shown[cid].strip()}" for cid, claim in claims.items()]
    lines += ["", "## Spec coverage", ""]
    lines += [f"- {ref}: {shown[ref].strip()}" for ref in pkg.get("specs") or []] or [f"None: {pkg['specs_none']}"]
    if (shown.get(FIXED) or "").strip():
        lines += ["", "## Addressed findings", "", shown[FIXED].strip()]
    lines += ["", "## Changed files", "", *(f"- {f}" for f in files), "", "## Open doubt", ""]
    lines.append((shown.get(DOUBT) or "").strip() or "None.")
    return "\n".join(lines) + "\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.{os.getpid()}.tmp"
    with open(temp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(temp, path)


def hand_in(repo, pkg, shown):
    check_shown(pkg, shown)
    if not folder(repo, pkg):
        raise CannotRun(f"{pkg['id']} has no worktree yet")
    head = commit(repo, pkg)
    delta = package_file.changed(repo, pkg["base"], pkg["branch"])
    if delta is None:
        raise CannotRun(f"cannot compare {pkg['base']} with {pkg['branch']}")
    files = [f"{path} (deleted)" if status == "D" else path for status, path in delta]
    if not files:
        raise Refuse(f"nothing has changed in {folder(repo, pkg)}; edits made elsewhere do not count")
    report = os.path.join(repo, pkg["report"])
    write(report, report_text(pkg, shown, head, files))
    now = time.time()
    at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now * 1000) % 1000:03d}Z"
    result = {"kind": "implementation", "outcome": "ready", "head_sha": head, "reason": None,
              "summary": pkg["objective"], "by": "own_work", "at": at}
    # Last, because the result is what says that the report is complete.
    write(checks_record.result_path(report), json.dumps(result, indent=2) + "\n")
    return {"commit": head}


def take_base(repo, pkg):
    tree = folder(repo, pkg)
    res = git(tree, "merge", "--no-ff", "--no-commit", pkg["base"])
    merging = _merging(tree)
    refused = res.returncode != 0 and not merging
    return {"merging": merging, "refused": (res.stderr or res.stdout).strip() if refused else None}


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo = os.path.abspath(argv[0])
    try:
        pkg = package_file.load(package_file.find(repo, argv[1]))
        print(json.dumps(take_base(repo, pkg) if argv[2] == "--take-base" else hand_in(repo, pkg, json.loads(argv[2]))))
    except Refuse as exc:
        sys.stderr.write(f"own_work: {exc}\n")
        return 1
    except (package_file.PackageError, CannotRun, ValueError) as exc:
        sys.stderr.write(f"own_work: {exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
