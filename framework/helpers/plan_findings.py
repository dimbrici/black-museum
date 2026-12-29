#!/usr/bin/env python3
"""What every package so far taught about planning, in one list.

    plan_findings.py <repo>     print it as Markdown, exit 0; usage error: exit 2

Reads `.planning/ledger/*.checks.json` and changes nothing, so the list is never out of date.

A reviewer says for each bug it proved what the plan did about it (`plan` of the case, see
fragments/review.md): `missing`, `wrong`, or `right`, which the coder then missed. The label
decides nothing about the package. A bug without one is listed as such. A package that replaces
another takes its failed cases over (review_cases.py); such a bug is listed once.

The goldfish, which reads a high-risk plan before the code, uses the same labels
(fragments/goldfish.md). Its findings are marked "before the code": nothing proved them.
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
            key = (case.get("folder"), case["run"], case["quote"])
            if key in seen:
                continue
            seen.add(key)
            row = plan_row(repo, pkg_id, case["claim"])
            lines[label_of(case)].append(f"- {pkg_id}: {' '.join(case['quote'].split())}" + (f"\n  plan: {row}" if row else ""))
    return lines


def goldfish_findings(found):
    """{label: [line]} of what the goldfish found."""
    lines = {label: [] for label in LABELS}
    for pkg_id, data in found:
        for finding in data.get("goldfish", {}).get("findings") or []:
            lines[label_of(finding)].append(f"- {pkg_id}, before the code: {finding['case']}\n  leads to: {finding['leads_to']}")
    return lines


def count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def report(repo):
    found = list(records(repo))
    proved, asked = bugs(repo, found), goldfish_findings(found)
    reviewed = sum("review" in data for _, data in found)
    total = sum(len(lines) for lines in proved.values())
    read = sum("goldfish" in data for _, data in found)
    questions = sum(len(lines) for lines in asked.values())
    by_label = {label: proved[label] + asked[label] for label in LABELS}
    counts = (f"{count(reviewed, 'package')} reviewed, {count(total, 'bug')} proved. "
              f"{count(read, 'plan')} read by the goldfish, {count(questions, 'finding')}.")
    parts = [f"# What the plans missed\n\n{counts}"]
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
