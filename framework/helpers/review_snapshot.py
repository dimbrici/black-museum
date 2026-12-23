#!/usr/bin/env python3
"""Snapshot a package's trees before a review and check nothing moved after.

    review_snapshot.py <repo> <ID> take <file>      write the snapshot as JSON
    review_snapshot.py <repo> <ID> compare <file>   compare the trees to it

Per tree (the repo, and the package worktree when set and different): HEAD
sha, `git status --porcelain` (minus .planning), and sha256 of every tracked
or untracked-not-ignored file that the package owns. At risk HIGH, every such
file is hashed. The package's report path is left out.

compare: exit 0 and "review_snapshot: unchanged (<n> files)", or exit 1 with
one line per difference (HEAD moved, status changed, changed: / added: /
removed: <path>). When the package has its own worktree, merges of other packages into the
main tree (merge_package.py commits) are not differences. Exit 2 for usage, package or snapshot file errors.
"""

import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import package_file

USAGE = "usage: review_snapshot.py <repo> <ID> take|compare <file>"


class SnapshotError(Exception):
    pass


def git(cwd, *args):
    res = subprocess.run(["git", "-C", cwd, *args], capture_output=True, check=False)
    if res.returncode != 0:
        raise SnapshotError(f"git {args[0]} failed in {cwd}: {res.stderr.decode(errors='replace').strip()}")
    return res.stdout.decode("utf-8", errors="replace")


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return "unreadable"
    return h.hexdigest()


def _abs(base, path):
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(base, path))


def _rel_in(root, path):
    rel = os.path.relpath(path, root)
    return None if rel.startswith("..") else rel


def tree_state(root, pkg, skip_rel):
    head = git(root, "rev-parse", "HEAD").strip()
    status = [
        line
        for line in git(root, "status", "--porcelain", "--untracked-files=all", *package_file.STATUS_PATHSPEC).splitlines()
        if line[3:] != skip_rel
    ]
    names = git(root, "ls-files", "-co", "--exclude-standard", "-z", *package_file.STATUS_PATHSPEC)
    everything = pkg["risk"] == "HIGH"
    files = {}
    for rel in sorted({n for n in names.split("\0") if n}):
        if rel == skip_rel or not (everything or package_file.owns(pkg["owned_paths"], rel)):
            continue
        full = os.path.join(root, rel)
        if os.path.isfile(full):
            files[rel] = _sha256(full)
    return {"head": head, "status": status, "files": files}


def snapshot(repo, pkg):
    roots = [repo]
    if pkg.get("worktree"):
        wt = _abs(repo, pkg["worktree"])
        if os.path.realpath(wt) != os.path.realpath(repo):
            roots.append(wt)
    report = _abs(repo, pkg["report"])
    return {
        root: tree_state(root, pkg, _rel_in(root, report))
        for root in roots
    }


def merged_files(root, old_head, new_head):
    """The files that merge_package.py's merges brought from old_head to new_head, or None when
    anything else moved HEAD there."""
    try:
        git(root, "merge-base", "--is-ancestor", old_head, new_head)
        commits = git(root, "log", "--first-parent", "--format=%P%x09%s", f"{old_head}..{new_head}").splitlines()
        names = git(root, "diff", "--name-only", "--no-renames", "-z", old_head, new_head)
    except SnapshotError:
        return None
    for commit in commits:
        parents, subject = commit.split("\t", 1)
        if len(parents.split()) != 2 or not subject.startswith("merge("):
            return None
    return {n for n in names.split("\0") if n}


def without_merges(root, old, new):
    """Both states of the main tree without what the merges of other packages did to it. A merge
    needs a clean tree, so an edit to a merged file still shows as a changed status."""
    merged = merged_files(root, old["head"], new["head"])
    if merged is None:
        return old, new
    kept = [{rel: sha for rel, sha in state["files"].items() if rel not in merged} for state in (old, new)]
    return {**old, "head": new["head"], "files": kept[0]}, {**new, "files": kept[1]}


def _label(roots, root, rel):
    return rel if root == roots[0] else os.path.join(root, rel)


def diff(old, new):
    problems = []
    roots = list(new)
    for root in roots:
        a, b = old.get(root), new[root]
        if a is None:
            problems.append(f"added tree: {root}")
            continue
        if root == roots[0] and len(roots) > 1 and a["head"] != b["head"]:
            a, b = without_merges(root, a, b)
        if a["head"] != b["head"]:
            problems.append(f"HEAD moved: {_label(roots, root, '.')} {a['head'][:7]} -> {b['head'][:7]}")
        if a["status"] != b["status"]:
            problems.append(f"status changed: {_label(roots, root, '.')}")
        for rel in sorted(set(a["files"]) | set(b["files"])):
            if rel not in b["files"]:
                problems.append(f"removed: {_label(roots, root, rel)}")
            elif rel not in a["files"]:
                problems.append(f"added: {_label(roots, root, rel)}")
            elif a["files"][rel] != b["files"][rel]:
                problems.append(f"changed: {_label(roots, root, rel)}")
    for root in old:
        if root not in new:
            problems.append(f"removed tree: {root}")
    return problems


def main(argv):
    if len(argv) != 4 or argv[2] not in ("take", "compare"):
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id, mode, path = os.path.abspath(argv[0]), argv[1], argv[2], argv[3]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"review_snapshot: {p}\n")
        return 2
    try:
        now = snapshot(repo, pkg)
        if mode == "take":
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(now, fh, indent=1, sort_keys=True)
            print(f"review_snapshot: took {sum(len(t['files']) for t in now.values())} files")
            return 0
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
        if not isinstance(old, dict):
            raise SnapshotError("not a snapshot")
    except (SnapshotError, OSError, ValueError) as exc:
        sys.stderr.write(f"review_snapshot: {exc}\n")
        return 2
    problems = diff(old, now)
    if problems:
        for p in problems:
            print(p)
        return 1
    print(f"review_snapshot: unchanged ({sum(len(t['files']) for t in now.values())} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
