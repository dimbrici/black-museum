#!/usr/bin/env python3
"""Do a reviewer's own cases bear out its verdict on package <ID>?

    review_cases.py <repo> <ID> <review-file> <result json>
        exit 0: the verdict stands; exit 1: one line per problem on stdout;
        exit 2: usage or package error

A case is one small test and the sentence it comes from. The result (orch_report's) holds them:

    {"kind": "review", "outcome": "pass"|"fail", "cases": [
      {"claim": "C1", "quote": "print `2.0s`", "run": "python3 -m pytest -q review_cases/test_x.py"},
      {"claim": "C2", "quote": "...", "not_tested": "<why>", "at": "src/a.py:12"}]}

The reviewer's test files are in the folder `<review-file>.cases`. The commands run at the root
of an export of the branch head, with that folder copied in as `review_cases`; exit 0 means the
sentence holds. So a case sees committed work only, and leaves nothing behind.

  every case   names a contract row, and quotes the human's request, the package's objective or
               contract, or a cited spec section word for word (line breaks aside)
  not_tested   needs the reason and the path:line that was read instead
  pass         every contract row has a case, and every case passes
  fail         at least one case fails

A case that failed a review (checks_record, `failed`) is run again in every later review of the
package, whether or not the next reviewer lists it. A package that replaces this one takes them
over, except those that quote words it no longer holds, such as a contract row it corrects.

judge(repo, pkg, review, result) returns ([problem], [case that fails]) for record_review.
"""

import json
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brief
import check_baseline
import checks_record
import package_file
from change_checks import git

USAGE = "usage: review_cases.py <repo> <ID> <review-file> <result json>"
CASES_SUFFIX = ".cases"
COPIED_AS = "review_cases"
CANNOT_RUN = (126, 127)
OUTPUT_LINES = 15


def flat(text):
    """Text without block-quote marks and line breaks, so a copied quote still matches."""
    return " ".join(re.sub(r"^[ \t]*>[ \t]?", "", text, flags=re.MULTILINE).split())


def quotable(repo, pkg):
    """Every text a case may quote."""
    texts = [*package_file.request(repo, pkg["id"]), pkg["objective"]]
    texts += [row[field] for row in pkg["contract"] for field in ("claim", "evidence")]
    for path, heading in package_file.spec_refs(pkg):
        text = build_brief.read(os.path.join(repo, path))
        texts.append(build_brief.copy_section(text, heading, path) if heading else text)
    return [flat(t) for t in texts]


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def line_exists(repo, head, at):
    path, _, line = at.rpartition(":") if _text(at) else ("", "", "")
    shown = git(repo, "show", f"{head}:{path}") if path and line.isdecimal() else None
    return shown is not None and shown.returncode == 0 and 1 <= int(line) <= len(shown.stdout.splitlines())


def case_problem(repo, pkg, head, texts, case):
    """What is wrong with the case as written, or None."""
    if not isinstance(case, dict):
        return "must be an object with claim, quote and run"
    ids = [row["id"] for row in pkg["contract"]]
    if case.get("claim") not in ids:
        return f"claim {case.get('claim')!r} is not one of {', '.join(ids)}"
    quote = case.get("quote")
    if not _text(quote) or not any(flat(quote) in text for text in texts):
        return f"quote {quote!r} is not in the request, the contract or a cited spec section; copy the sentence exactly"
    if _text(case.get("run")) == _text(case.get("not_tested")):
        return "give either run or not_tested with the reason"
    if case.get("not_tested") and not line_exists(repo, head, case.get("at")):
        return f"not_tested needs at: the path:line you read instead, on the branch; got {case.get('at')!r}"
    return None


def last_lines(*streams):
    lines = [l for s in streams for l in s.decode("utf-8", "replace").splitlines() if l.strip()]
    return "\n".join(f"    {l}" for l in lines[-OUTPUT_LINES:])


def run_cases(repo, head, folder, cases):
    """[(case, exit code or None on timeout, output)] for each case with a command."""
    tree = tempfile.mkdtemp(prefix="review-cases-")
    try:
        if not check_baseline.export_tree(repo, head, tree):
            raise OSError(f"cannot export {head}")
        if os.path.isdir(folder):
            shutil.copytree(folder, os.path.join(tree, COPIED_AS), dirs_exist_ok=True)
        rows = []
        for case in cases:
            code, out, err = check_baseline.run_full(case["run"], tree)
            rows.append((case, code, last_lines(out, err)))
        return rows
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def earlier_failures(repo, pkg):
    """The cases that failed a review of this package, or before its first one those of the package it replaces."""
    review = checks_record.load(repo, pkg["id"]).get("review")
    if review:
        return review.get("failed") or []
    if not pkg.get("replaces"):
        return []
    texts = quotable(repo, pkg)
    old = package_file.load(package_file.find(repo, pkg["replaces"]))
    return [case for case in earlier_failures(repo, old) if any(flat(case["quote"]) in text for text in texts)]


def judge(repo, pkg, review, result):
    """([why the verdict does not stand], [cases that fail, each with its folder])."""
    head = checks_record.branch_head(repo, pkg["branch"])
    if head is None:
        return [f"branch {pkg['branch']} does not exist"], []
    cases, passing = result.get("cases") or [], result["outcome"] == "pass"
    try:
        texts = quotable(repo, pkg)
    except build_brief.Refuse as exc:
        return [str(exc)], []
    found = [(n, case_problem(repo, pkg, head, texts, case)) for n, case in enumerate(cases, 1)]
    problems = [f"case {n}: {why}" for n, why in found if why]
    if problems:
        return problems, []
    if passing:
        covered = {case["claim"] for case in cases}
        problems = [f"{row['id']} has no case" for row in pkg["contract"] if row["id"] not in covered]

    folder = review + CASES_SUFFIX
    names = {id(case): f"case {n} ({case['claim']})" for n, case in enumerate(cases, 1)}
    rows = run_cases(repo, head, folder, [case for case in cases if case.get("run")])
    for case in earlier_failures(repo, pkg):
        names[id(case)] = f"a case of an earlier review ({case['claim']}, \"{case['quote']}\")"
        rows += run_cases(repo, head, case["folder"], [case])

    failing = []
    for case, code, output in rows:
        said = f"{names[id(case)]}: `{case['run']}` {check_baseline.exit_text(code)}\n{output}".rstrip()
        if code in CANNOT_RUN:
            problems.append(f"{said}\n  It cannot run in a clean copy of the branch.")
        elif code != 0:
            failing.append({"folder": folder, **case})
            if passing:
                problems.append(said)
    if not passing and not failing:
        problems.append("no case fails, so nothing shows the problem; add the case that does, or report pass")
    return problems, failing


def main(argv):
    if len(argv) != 4:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id, review = os.path.abspath(argv[0]), argv[1], argv[2]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
        problems, _ = judge(repo, pkg, os.path.join(repo, review), json.loads(argv[3]))
    except (package_file.PackageError, OSError, ValueError) as exc:
        sys.stderr.write(f"review_cases: {exc}\n")
        return 2
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
