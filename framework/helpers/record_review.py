#!/usr/bin/env python3
"""Record a reviewer's verdict for package <ID> from its orch_report result.

    record_review.py <repo> <ID> <review-file>   print "record_review: PASS|FAIL <ID> at <sha>", exit 0;
                                                 no usable verdict: message on stderr, exit 1;
                                                 package or usage error: exit 2

Reads `<review-file>.result.json` written by `orch_report`: kind must be "review" and outcome
must be "pass" or "fail". "insufficient", "question", "no_report", another kind, or a missing
result file records nothing, and neither does a verdict its own cases do not bear out
(review_cases.py, which runs them). The verdict is tied to the package branch's head now;
orch_run runs this only after it proved the tree unchanged; `bm verdict` proves that for a pass
only, because the cases of a fail ran on that head.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file
import review_cases

USAGE = "usage: record_review.py <repo> <ID> <review-file>"
VERDICTS = {"pass": "PASS", "fail": "FAIL"}


def verdict(worker_result):
    if not isinstance(worker_result, dict) or worker_result.get("kind") != "review":
        return None
    return VERDICTS.get(worker_result.get("outcome"))


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id, review = os.path.abspath(argv[0]), argv[1], argv[2]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"record_review: {p}\n")
        return 2
    review_abs = review if os.path.isabs(review) else os.path.normpath(os.path.join(repo, review))
    try:
        with open(review_abs, encoding="utf-8") as fh:
            review_text = fh.read()
    except OSError as exc:
        sys.stderr.write(f"record_review: cannot read {review}: {exc.strerror}\n")
        return 2
    if not review_text.strip():
        sys.stderr.write(f"record_review: {review} is empty; nothing recorded\n")
        return 1
    worker_result, err = checks_record.read_worker_result(review_abs)
    if worker_result is None:
        sys.stderr.write(f"record_review: {err}; nothing recorded\n")
        return 1
    result = verdict(worker_result)
    if result is None:
        sys.stderr.write(
            f"record_review: {checks_record.result_path(review)} has kind={worker_result.get('kind')!r} "
            f"outcome={worker_result.get('outcome')!r}, not a review pass/fail; nothing recorded\n"
        )
        return 1
    head = checks_record.branch_head(repo, pkg["branch"])
    if head is None:
        sys.stderr.write(f"record_review: branch {pkg['branch']} does not exist\n")
        return 2
    try:
        problems, failing = review_cases.judge(repo, pkg, review_abs, worker_result)
    except (package_file.PackageError, OSError) as exc:
        sys.stderr.write(f"record_review: {exc}\n")
        return 2
    if problems:
        sys.stderr.write("record_review: the cases do not bear out the verdict; nothing recorded\n")
        sys.stderr.writelines(f"{p}\n" for p in problems)
        return 1
    failed = review_cases.earlier_failures(repo, pkg)
    failed += [case for case in failing if case not in failed]
    checks_record.record(repo, pkg_id, "review", commit=head, result=result, failed=failed)
    print(f"record_review: {result} {pkg_id} at {head[:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
