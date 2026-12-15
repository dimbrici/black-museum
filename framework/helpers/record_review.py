#!/usr/bin/env python3
"""Record a reviewer's verdict for package <ID> from its review file.

    record_review.py <repo> <ID> <review-file>   print "record_review: PASS|FAIL <ID> at <sha>", exit 0;
                                                 no usable verdict: message on stderr, exit 1;
                                                 package or usage error: exit 2

The review file's last non-empty line must be `REVIEW_COMPLETE: <ID> RESULT=<PASS|FAIL> REPORT=...`.
`REVIEW_INSUFFICIENT`, another id, or no marker records nothing. The verdict is tied to the
package branch's head now; orch_check_review runs this only after it proved the tree unchanged.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file

USAGE = "usage: record_review.py <repo> <ID> <review-file>"
MARKER = re.compile(r"^REVIEW_COMPLETE: (\S+) RESULT=(PASS|FAIL)\b")


def verdict(text, pkg_id):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    m = MARKER.match(lines[-1]) if lines else None
    return m.group(2) if m and m.group(1) == pkg_id else None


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
    try:
        with open(os.path.join(repo, review), encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        sys.stderr.write(f"record_review: cannot read {review}: {exc.strerror}\n")
        return 2
    result = verdict(text, pkg_id)
    if result is None:
        sys.stderr.write(f"record_review: {review} does not end in REVIEW_COMPLETE: {pkg_id} RESULT=PASS|FAIL; nothing recorded\n")
        return 1
    head = checks_record.branch_head(repo, pkg["branch"])
    if head is None:
        sys.stderr.write(f"record_review: branch {pkg['branch']} does not exist\n")
        return 2
    checks_record.record(repo, pkg_id, "review", commit=head, result=result)
    print(f"record_review: {result} {pkg_id} at {head[:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
