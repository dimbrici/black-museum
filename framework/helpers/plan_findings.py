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
import review_cases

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
    return next((one_line(f"{row['id']}: {row['claim']}") for row in rows if row["id"] == claim), None)


def one_line(text):
    return " ".join(text.split())


def label_of(case):
    label = case.get("plan")
    return label if isinstance(label, str) and label in LABELS else None


def bugs(repo, found):
    """{label: [line]} of each proved bug, once.

    The same bug is a case that a replacing package took over, or one that a later review wrote
    again: the same command and quoted sentence. It belongs to the package that had it first, and
    takes the first label any review gave it.
    """
    seen, once = {}, []
    # A replaced package comes before the one that replaces it.
    for pkg_id, data in sorted(found, key=lambda record: len(package_file.replaces(repo, record[0]))):
        for case in data.get("review", {}).get("failed") or []:
            test = (case["run"], review_cases.flat(case["quote"]))
            keys = [(case.get("folder"), *test), (pkg_id, *test)]
            entry = next((seen[key] for key in keys if key in seen), None)
            if entry is None:
                entry = {"pkg_id": pkg_id, "case": case, "label": None}
                once.append(entry)
            entry["label"] = entry["label"] or label_of(case)
            seen.update(dict.fromkeys(keys, entry))

    lines = {label: [] for label in LABELS}
    for entry in once:
        pkg_id, case = entry["pkg_id"], entry["case"]
        row = plan_row(repo, pkg_id, case["claim"])
        lines[entry["label"]].append(f"- {pkg_id}: {one_line(case['quote'])}" + (f"\n  plan: {row}" if row else ""))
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
