#!/usr/bin/env python3
"""Record CRAP and duplication deltas for a package. A recorder, never a gate.

    check_metrics.py <repo> <ID>
    check_metrics.py <repo> --tree

Measures the package's base and its branch head the same way, each in a temporary detached
worktree: `crapper`, then `dryer --edn --threshold 0.8`, reading .metrics/crap.edn and
.metrics/dry.edn. Both tools must be on PATH; nothing is ever installed.

A CRAP finding is a head function with CRAP above 10 that is new, or worse than on base.
A duplication finding is a head candidate (score 0.8 or more) whose language, pair of files
and pair of node counts are not on base; line numbers are not compared, so moved code is
not new.

These numbers measure shape, not correctness, so nothing routes or blocks on them: they are
kept for evals and as evidence a reviewer may read. Prints "note <finding>" per finding, then
"check_metrics: recorded (<n> findings)" (exit 0). A missing tool, a timeout, a failing tool or
an unreadable snapshot prints "check_metrics: not measured: <reason>" (exit 0). Exit 2 for usage
or package errors. The result is recorded in .planning/ledger/<ID>.checks.json as "metrics"
(MEASURED or UNMEASURED, with the findings or the reason).

`--tree` measures what is staged in the main tree against HEAD (the Orchestrator's fast track):
the staged tree (`git write-tree`) gets a throwaway commit object, measured like a branch head,
and the result is recorded in .planning/ledger/fast-track.checks.json with the tree sha as its
commit. Nothing staged prints "check_metrics: nothing staged" (exit 2). It records metrics
only: the fast-track gate the guard reads is written by the handoff check's --staged mode.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file

USAGE = "usage: check_metrics.py <repo> <ID> | check_metrics.py <repo> --tree"
TREE_ID = "fast-track"
TOOLS = ("crapper", "dryer")
TIMEOUT = 900
CRAP_LIMIT = 10
DRY_THRESHOLD = 0.8


class MeasureError(Exception):
    pass


# ---- a small EDN reader: maps, vectors, lists, keywords, strings, numbers, nil, booleans ----

_TOKEN_END = set(' \t\r\n,;"()[]{}')
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"'}


def _skip(text, i):
    while i < len(text):
        if text[i] in " \t\r\n,":
            i += 1
        elif text[i] == ";":
            while i < len(text) and text[i] != "\n":
                i += 1
        else:
            break
    return i


def _string(text, i):
    out = []
    i += 1
    while i < len(text):
        ch = text[i]
        if ch == '"':
            return "".join(out), i + 1
        if ch == "\\":
            i += 1
            if i >= len(text):
                break
            ch = _ESCAPES.get(text[i], text[i])
        out.append(ch)
        i += 1
    raise ValueError("unterminated string")


def _atom(text, i):
    j = i
    while j < len(text) and text[j] not in _TOKEN_END:
        j += 1
    word = text[i:j]
    if not word:
        raise ValueError(f"unexpected character {text[i]!r}")
    if word.startswith(":"):
        return word[1:], j
    for literal, value in (("nil", None), ("true", True), ("false", False)):
        if word == literal:
            return value, j
    if re.fullmatch(r"[+-]?\d+N?", word):
        return int(word.rstrip("N")), j
    if re.fullmatch(r"[+-]?\d+(\.\d*)?([eE][+-]?\d+)?M?", word):
        return float(word.rstrip("M")), j
    return word, j


def _collection(text, i, close):
    items = []
    i = _skip(text, i + 1)
    while i < len(text) and text[i] != close:
        value, i = _value(text, i)
        items.append(value)
        i = _skip(text, i)
    if i >= len(text):
        raise ValueError("unterminated collection")
    return items, i + 1


def _value(text, i):
    i = _skip(text, i)
    if i >= len(text):
        raise ValueError("unexpected end of input")
    ch = text[i]
    if ch == '"':
        return _string(text, i)
    if ch in "[(":
        return _collection(text, i, "]" if ch == "[" else ")")
    if ch == "{":
        items, i = _collection(text, i, "}")
        if len(items) % 2:
            raise ValueError("map with an odd number of forms")
        return dict(zip(items[::2], items[1::2])), i
    return _atom(text, i)


def _parse_edn(text):
    value, i = _value(text, 0)
    if _skip(text, i) != len(text):
        raise ValueError("trailing text after the value")
    return value


# ---- measuring ----

def _run_tool(argv, tree):
    try:
        res = subprocess.run(argv, cwd=tree, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise MeasureError(f"{argv[0]} timed out after {TIMEOUT}s")
    except OSError as exc:
        raise MeasureError(f"{argv[0]} could not run: {exc}")
    if res.returncode != 0:
        raise MeasureError(f"{argv[0]} exited {res.returncode}")


def _snapshot(tree, name, key):
    path = os.path.join(tree, ".metrics", name)
    try:
        with open(path, encoding="utf-8") as fh:
            data = _parse_edn(fh.read())
    except OSError:
        raise MeasureError(f"{name} was not written")
    except ValueError as exc:
        raise MeasureError(f"{name} cannot be read: {exc}")
    rows = data.get(key) if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise MeasureError(f"{name} has no :{key} list")
    return rows


def _measure_tree(tree):
    _run_tool(["crapper"], tree)
    _run_tool(["dryer", "--edn", "--threshold", str(DRY_THRESHOLD)], tree)
    return _snapshot(tree, "crap.edn", "entries"), _snapshot(tree, "dry.edn", "candidates")


def _measure(repo, commit):
    tmp = tempfile.mkdtemp(prefix="metrics-")
    tree = os.path.join(tmp, "tree")
    try:
        add = subprocess.run(
            ["git", "-C", repo, "worktree", "add", "--detach", tree, commit],
            capture_output=True, text=True, check=False,
        )
        if add.returncode != 0:
            raise MeasureError(f"cannot check out {commit[:7]}")
        return _measure_tree(tree)
    finally:
        subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", tree], capture_output=True, check=False)
        shutil.rmtree(tmp, ignore_errors=True)


# ---- comparing ----

def _crap_of(entry):
    value = entry.get("crap")
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _crap_key(entry):
    return entry.get("namespace"), entry.get("name")


def crap_findings(base, head):
    before = {_crap_key(e): _crap_of(e) for e in base}
    out = []
    for entry in head:
        crap = _crap_of(entry)
        if crap is None or crap <= CRAP_LIMIT:
            continue
        key = _crap_key(entry)
        old = before.get(key)
        if key in before and old is not None and old >= crap:
            continue
        was = "new" if old is None else f"base {old:.1f}"
        out.append(f"crap: {key[0]} {key[1]} {crap:.1f} ({was})")
    return out


def _dup_key(cand):
    left, right = cand.get("left") or {}, cand.get("right") or {}
    return (
        cand.get("language"),
        tuple(sorted(str(s.get("file")) for s in (left, right))),
        tuple(sorted(str(n) for n in (cand.get("left-nodes"), cand.get("right-nodes")))),
    )


def _place(side):
    return f"{side.get('file')}:{side.get('start-line')}-{side.get('end-line')}"


def dup_findings(base, head):
    seen = {_dup_key(c) for c in base}
    out = []
    for cand in head:
        score = cand.get("score")
        if not isinstance(score, (int, float)) or score < DRY_THRESHOLD or _dup_key(cand) in seen:
            continue
        out.append(f"dup: {_place(cand.get('left') or {})} ~ {_place(cand.get('right') or {})} score {score}")
    return out


def compare(base, head):
    (base_crap, base_dry), (head_crap, head_dry) = base, head
    return crap_findings(base_crap, head_crap) + dup_findings(base_dry, head_dry)


def check(pkg, repo):
    """Measure and record. Returns (result, lines): MEASURED or UNMEASURED, and one line per
    finding (or the reason it could not be measured). None if the branch is missing."""
    head = checks_record.branch_head(repo, pkg["branch"])
    if head is None:
        return None, [f"branch {pkg['branch']} does not exist"]
    return _measure_and_record(repo, pkg["id"], pkg["base"], head, head)


def _measure_and_record(repo, record_id, base, head, recorded):
    try:
        missing = [t for t in TOOLS if not shutil.which(t)]
        if missing:
            raise MeasureError(f"{missing[0]} is not installed")
        findings = compare(_measure(repo, base), _measure(repo, head))
    except Exception as exc:  # noqa: BLE001 - a recorder must never fail the check that calls it
        checks_record.record(repo, record_id, "metrics", commit=recorded, result="UNMEASURED", findings=[str(exc)])
        return "UNMEASURED", [str(exc)]
    checks_record.record(repo, record_id, "metrics", commit=recorded, result="MEASURED", findings=findings)
    return "MEASURED", findings


def _git_out(repo, *args):
    res = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=False)
    return res.stdout.strip() if res.returncode == 0 else None


def staged_commit(repo):
    """The staged changes in the main tree as a throwaway commit object on top of HEAD (no ref
    moves), so they can be checked like a branch head: (head, commit, tree), or
    (None, reason, None) if nothing is staged or git fails."""
    head = _git_out(repo, "rev-parse", "--verify", "-q", "HEAD^{commit}")
    head_tree = _git_out(repo, "rev-parse", "HEAD^{tree}")
    tree = _git_out(repo, "write-tree")
    if not (head and head_tree and tree):
        return None, "cannot read HEAD or the index", None
    if tree == head_tree:
        return None, "nothing staged", None
    commit = _git_out(
        repo, "-c", "user.name=staged", "-c", "user.email=staged@localhost", "-c", "commit.gpgsign=false",
        "commit-tree", tree, "-p", head, "-m", "staged",
    )
    if commit is None:
        return None, "cannot make a commit of the staged tree", None
    return head, commit, tree


def check_tree(repo):
    """Measure the staged changes in the main tree against HEAD; the record is "fast-track" with
    the tree sha as its commit. (None, [reason]) if nothing is staged or git fails."""
    head, commit, tree = staged_commit(repo)
    if head is None:
        return None, [commit]
    return measure_staged(repo, head, commit, tree)


def measure_staged(repo, head, commit, tree):
    """Measure a staged_commit() result and record it under "fast-track" at the tree sha."""
    return _measure_and_record(repo, TREE_ID, head, commit, tree)


def _report(result, lines):
    if result == "UNMEASURED":
        print(f"check_metrics: not measured: {lines[0]}")
        return 0
    for line in lines:
        print(f"note {line}")
    print(f"check_metrics: recorded ({len(lines)} findings)")
    return 0


def main(argv):
    if len(argv) == 2 and argv[1] == "--tree":
        result, lines = check_tree(os.path.abspath(argv[0]))
        if result is None:
            print(f"check_metrics: {lines[0]}")
            return 2
        return _report(result, lines)
    if len(argv) != 2:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id = os.path.abspath(argv[0]), argv[1]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"check_metrics: {p}\n")
        return 2
    result, lines = check(pkg, repo)
    if result is None:
        sys.stderr.write(f"check_metrics: {lines[0]}\n")
        return 2
    return _report(result, lines)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
