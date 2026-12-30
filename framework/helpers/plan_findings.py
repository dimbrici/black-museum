#!/usr/bin/env python3
"""What every package so far taught about planning, in one list.

    plan_findings.py <repo>     print it as Markdown, exit 0; usage error: exit 2

Reads `.planning/ledger/*.checks.json` and changes nothing, so the list is never out of date.

A reviewer says for each bug it proved what the plan did about it (`plan` of the case, see
fragments/review-cases.md): `missing`, `wrong`, or `right`, which the coder then missed. The label
decides nothing about the package. A bug without one is listed as such. A bug is listed once, also
when a replacing package takes its case over (review_cases.py) or the next review writes it again.
"""

import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks_record
import package_file

USAGE = "usage: plan_findings.py <repo>"
LABELS = {
    "missing": "Missing from the plan",
    "wrong": "Wrong in the plan",
    "right": "Right in the plan, missed by the coder",
    None: "The reviewer did not say",
}


def records(repo):
    """(package id, its check records) of every package that has some."""
    for path in sorted(glob.glob(os.path.join(repo, ".planning", "ledger", "*" + checks_record.SUFFIX))):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise TypeError("not an object")
        except (OSError, TypeError, ValueError) as exc:
            sys.stderr.write(f"plan_findings: left out {path}: {exc}\n")
            continue
        yield os.path.basename(path).removesuffix(checks_record.SUFFIX), data


def plan_row(repo, pkg_id, claim):
    """The contract row a bug is about, or None when it is about the request or a rule."""
    try:
        rows = package_file.load(package_file.find(repo, pkg_id))["contract"]
    except package_file.PackageError:
        return None
    return next((f"{row['id']}: {row['claim']}" for row in rows if row["id"] == claim), None)


def label_of(case):
    label = case.get("plan")
    return label if isinstance(label, str) and label in LABELS else None


def bugs(repo, found):
    """{label: [line]} of each proved bug, once."""
    seen, lines = set(), {label: [] for label in LABELS}
    for pkg_id, data in found:
        for case in data.get("review", {}).get("failed") or []:
            # The same test taken over by a replacing package, or written again by the next review.
            taken_over = (case.get("folder"), case["run"], case["quote"])
            written_again = (pkg_id, case["run"], case["quote"])
            if taken_over in seen or written_again in seen:
                continue
            seen.update((taken_over, written_again))
            row = plan_row(repo, pkg_id, case["claim"])
            lines[label_of(case)].append(f"- {pkg_id}: {' '.join(case['quote'].split())}" + (f"\n  plan: {row}" if row else ""))
    return lines


def count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def report(repo):
    found = list(records(repo))
    by_label = bugs(repo, found)
    reviewed = sum("review" in data for _, data in found)
    total = sum(len(lines) for lines in by_label.values())
    parts = [f"# What the plans missed\n\n{count(reviewed, 'package')} reviewed, {count(total, 'bug')} proved."]
    parts += [f"## {title} ({len(by_label[label])})\n" + "\n".join(by_label[label])
              for label, title in LABELS.items() if by_label[label]]
    return "\n\n".join(parts)


def main(argv):
    if len(argv) != 1:
        sys.stderr.write(USAGE + "\n")
        return 2
    print(report(os.path.abspath(argv[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
