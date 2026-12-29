#!/usr/bin/env python3
"""Record what the goldfish, a fresh reader of a high-risk plan, found before any code.

    record_goldfish.py <repo> <ID> <report-file>
        prints its findings, one block each, or nothing when it has none; exit 0
        usage or package error: exit 2

Reads `<report-file>.result.json`, written by `orch_report`. It never says no: a reader that
found nothing, ran out of time or vanished is recorded as such, and the package goes on. The
record is `goldfish` in <ID>.checks.json, which plan_findings.py lists beside the reviews.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file

USAGE = "usage: record_goldfish.py <repo> <ID> <report-file>"


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id, report = os.path.abspath(argv[0]), argv[1], argv[2]
    try:
        package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        sys.stderr.writelines(f"record_goldfish: {p}\n" for p in exc.problems)
        return 2
    result, _ = checks_record.read_worker_result(os.path.join(repo, report))
    answered = result is not None and result["kind"] == "goldfish" and result["outcome"] == "done"
    findings = (result.get("findings") or []) if answered else []
    checks_record.record(repo, pkg_id, "goldfish", answered=answered, findings=findings)
    print("\n\n".join(
        f"{n}. The plan is {f['plan']} here: {f['case']}\n   Leads to: {f['leads_to']}\n   Against: \"{f['quote']}\""
        for n, f in enumerate(findings, 1)
    ))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
