#!/usr/bin/env python3
"""Create the Git worktree and branch an implementation package runs in.

    prepare_worktree.py <repo> <ID>    print {"worktree": "<path>", "branch": "<branch>", "created": <bool>}
                                       (exit 0); any problem: "prepare_worktree: <msg>" on stderr, exit 2

Run by orch_dispatch before it starts an Executor, so no worker has to create its own
worktree. The path is the package's `worktree` when it has one, else `<repo>.worktrees/<ID>`
beside the repo, and the path is then written into the package file so every other helper
(check_report, review_snapshot, build_brief) reads the same one.

It also adds `__pycache__/` to the repo's info/exclude.

Running it twice leaves the same result: a worktree that already holds the package branch is
reused. A branch that does not exist is created from the package `base`. A path that exists
but is not a worktree on that branch is an error, and nothing is overwritten.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import package_file

USAGE = "usage: prepare_worktree.py <repo> <ID>"


class Refuse(Exception):
    pass


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=False)


def default_path(repo, pkg_id):
    return os.path.join(os.path.dirname(repo), os.path.basename(repo) + ".worktrees", pkg_id)


def worktree_branches(repo):
    """{realpath: branch} for every linked worktree."""
    res = git(repo, "worktree", "list", "--porcelain")
    if res.returncode != 0:
        raise Refuse(f"git worktree list failed: {res.stderr.strip()}")
    out, path = {}, None
    for line in res.stdout.splitlines():
        if line.startswith("worktree "):
            path = os.path.realpath(line[9:])
        elif line.startswith("branch refs/heads/") and path:
            out[path] = line[len("branch refs/heads/"):]
    return out


def ignore_python_cache(repo):
    """Running Python checks leaves __pycache__ folders behind, which must not count as
    unsaved work. info/exclude is shared by the main tree and every worktree."""
    res = git(repo, "rev-parse", "--git-path", "info/exclude")
    if res.returncode != 0:
        raise Refuse(f"git rev-parse failed: {res.stderr.strip()}")
    path = os.path.join(repo, res.stdout.strip())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+", encoding="utf-8") as fh:
        fh.seek(0)
        text = fh.read()
        if "__pycache__/" not in text.splitlines():
            fh.write(("\n" if text and not text.endswith("\n") else "") + "__pycache__/\n")


def record_path(path, worktree):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if not text.endswith("\n"):
        text += "\n"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text + f"worktree: {worktree}\n")


def prepare(repo, pkg_id):
    pkg_path = package_file.find(repo, pkg_id)
    pkg = package_file.load(pkg_path)
    branch, base = pkg["branch"], pkg["base"]
    given = pkg.get("worktree")
    target = os.path.abspath(os.path.join(repo, given)) if given else default_path(repo, pkg_id)
    if git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{base}").returncode != 0:
        raise Refuse(f"base branch {base} does not exist")

    ignore_python_cache(repo)
    on_disk = worktree_branches(repo).get(os.path.realpath(target))
    created = False
    if on_disk is not None:
        if on_disk != branch:
            raise Refuse(f"{target} is a worktree on {on_disk}, not on {branch}")
    elif os.path.exists(target):
        raise Refuse(f"{target} exists and is not a worktree")
    else:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        have_branch = git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode == 0
        args = ["worktree", "add", target, branch] if have_branch else ["worktree", "add", "-b", branch, target, base]
        res = git(repo, *args)
        if res.returncode != 0:
            raise Refuse(f"git {' '.join(args)} failed: {res.stderr.strip()}")
        created = True
    if not given:
        record_path(pkg_path, target)
    return {"worktree": target, "branch": branch, "created": created}


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(USAGE + "\n")
        return 2
    try:
        print(json.dumps(prepare(os.path.abspath(argv[0]), argv[1])))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"prepare_worktree: {p}\n")
        return 2
    except Refuse as exc:
        sys.stderr.write(f"prepare_worktree: {exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
