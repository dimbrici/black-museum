#!/usr/bin/env python3
"""Drift check, code-only layer: do the files and symbols the specs cite still exist?

    check_spec_refs.py <repo> [--specs DIR] [--out PATH]

Scans every *.md under DIR (with no --specs, both .planning/specs and
.planning/spec, relative to the repo), skipping fenced code blocks. References
are inline code spans and Markdown link
targets. A path (no whitespace, a "/" or a file extension, optional :N, :N-M,
#LN or #LN-LM suffix) must exist next to the spec, from the repo root, or as the end
of some repo path (a bare file name or a partial path), and with a line suffix the file
must be that long; glob and placeholder spans, flags, @package names and
URLs are ignored. A symbol
(`name()` or `a.b.name()`) must have its last name as a whole word somewhere in
the tracked files (git grep, .planning excluded); outside a git repo symbols are
not checked. Each missing reference is reported once per spec, at its first line.

Prints "MISSING <kind> <spec>:<line> <reference>: <why>" per miss, then
"check_spec_refs: <n> missing of <total> references in <s> spec file(s)". Exit 0
when nothing is missing, 1 when something is, 2 for usage errors. --out PATH
(relative to the repo) also writes the result as a Markdown table.
"""

import argparse
import datetime
import os
import re
import subprocess
import sys

SPAN = re.compile(r"`([^`]+)`")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SYMBOL = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*\(\)$")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
EXTENSION = re.compile(r"\.(?=[A-Za-z0-9]{0,4}[A-Za-z])[A-Za-z0-9]{1,5}$")
LINE_SUFFIX = re.compile(r"^(.+?)(?::(\d+)(?:-(\d+))?|#L(\d+)(?:-L?(\d+))?)$")
PLACEHOLDER = set("*?<>{}$")


def parse_refs(text):
    """[(line number, kind, reference)] in order; kind is path, link or symbol."""
    refs, fence = [], None
    for num, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = None if fence == stripped[:3] else (fence or stripped[:3])
            continue
        if fence:
            continue
        for span in SPAN.findall(line):
            if SYMBOL.match(span):
                refs.append((num, "symbol", span))
            elif _is_path(span):
                refs.append((num, "path", span))
        for target in LINK.findall(SPAN.sub("", line)):
            target = target.split("#")[0]
            if target and not SCHEME.match(target):
                refs.append((num, "link", target))
    return refs


def _is_path(span):
    if re.search(r"\s", span) or SCHEME.match(span) or span.startswith(("-", "@")) or PLACEHOLDER & set(span):
        return False
    path = _split_suffix(span)[0]
    return "/" in path or bool(EXTENSION.search(path))


def _split_suffix(ref):
    """(path, last line cited or None)."""
    m = LINE_SUFFIX.match(ref)
    if not m:
        return ref, None
    last = m.group(3) or m.group(5) or m.group(2) or m.group(4)
    return m.group(1), int(last)


def _inside(repo, path):
    real = os.path.realpath(path)
    return real == repo or real.startswith(repo + os.sep)


SKIP_DIRS = {".git", "node_modules"}


def file_index(repo):
    """Every file and directory in the repo, repo-relative with "/" separators."""
    index = []
    for base, dirs, names in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        rel = os.path.relpath(base, repo).replace(os.sep, "/")
        index += [n if rel == "." else f"{rel}/{n}" for n in dirs + sorted(names)]
    return index


def _somewhere(index, path):
    """A repo path that ends with path (a bare name or a partial path), or None."""
    tail = "/" + path.rstrip("/")
    return next((p for p in index if ("/" + p).endswith(tail)), None)


def path_problem(repo, spec_dir, kind, ref, index=None):
    path, last = _split_suffix(ref) if kind == "path" else (ref, None)
    candidates = [os.path.join(spec_dir, path), os.path.join(repo, path)]
    if kind == "path" and index is not None:
        hit = _somewhere(index, path)
        if hit:
            candidates.append(os.path.join(repo, hit))
    found = next((c for c in candidates if os.path.exists(c) and _inside(repo, c)), None)
    if not found:
        return "no such file or directory"
    if last is not None and os.path.isfile(found):
        with open(found, encoding="utf-8", errors="replace") as fh:
            count = len(fh.read().splitlines())
        if count < last:
            return f"file has {count} lines"
    return None


def symbol_found(repo, ref):
    name = ref[:-2].split(".")[-1]
    res = subprocess.run(
        ["git", "-C", repo, "grep", "-q", "-w", "-F", name, "--", ".", ":(exclude).planning"],
        capture_output=True,
        check=False,
    )
    return res.returncode == 0


def is_git_repo(repo):
    res = subprocess.run(["git", "-C", repo, "rev-parse", "--git-dir"], capture_output=True, check=False)
    return res.returncode == 0


def spec_files(root):
    found = []
    for base, _dirs, names in os.walk(root):
        found += [os.path.join(base, n) for n in names if n.endswith(".md")]
    return sorted(found)


def main(argv):
    parser = argparse.ArgumentParser(prog="check_spec_refs.py")
    parser.add_argument("repo")
    parser.add_argument("--specs")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    repo = os.path.realpath(args.repo)
    if not os.path.isdir(repo):
        sys.stderr.write(f"check_spec_refs: no such repo: {args.repo}\n")
        return 2
    if args.specs:
        roots = [args.specs]
    else:
        roots = [".planning/specs", ".planning/spec"]
    existing = [root for root in roots if os.path.isdir(os.path.join(repo, root))]
    if not existing:
        if args.specs:
            print(f"check_spec_refs: no specs in {args.specs}")
        else:
            print("check_spec_refs: no specs in .planning/specs or .planning/spec")
        return 0
    git_ok = is_git_repo(repo)
    if not git_ok:
        print("check_spec_refs: not a git repo, symbols not checked")
    files = []
    for root in existing:
        files += spec_files(os.path.join(repo, root))
    rows, total, index = [], 0, None
    for spec in files:
        with open(spec, encoding="utf-8", errors="replace") as fh:
            refs = parse_refs(fh.read())
        rel, seen = os.path.relpath(spec, repo), set()
        for num, kind, ref in refs:
            if (kind, ref) in seen or (kind == "symbol" and not git_ok):
                continue
            seen.add((kind, ref))
            total += 1
            if kind == "symbol":
                why = None if symbol_found(repo, ref) else "not found in tracked code"
            else:
                if index is None:
                    index = file_index(repo)
                why = path_problem(repo, os.path.dirname(spec), kind, ref, index)
            if why:
                rows.append((rel, num, "symbol" if kind == "symbol" else "path", ref, why))
    for rel, num, kind, ref, why in rows:
        print(f"MISSING {kind} {rel}:{num} {ref}: {why}")
    summary = f"check_spec_refs: {len(rows)} missing of {total} references in {len(files)} spec file(s)"
    print(summary)
    if args.out:
        write_report(os.path.join(repo, args.out), summary, rows)
    return 1 if rows else 0


def write_report(path, summary, rows):
    lines = [f"# Spec reference check {datetime.date.today().isoformat()}", "", summary, ""]
    if rows:
        lines += ["| Spec | Kind | Reference | Problem |", "| --- | --- | --- | --- |"]
        lines += [f"| {rel}:{num} | {kind} | {ref} | {why} |" for rel, num, kind, ref, why in rows]
    else:
        lines.append("No missing references.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
