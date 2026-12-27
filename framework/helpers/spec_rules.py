"""Rules from .planning/spec/SPEC.md.

PATH is the spec file.  parse(text) reads every rule heading, written
``R<number>: <name>`` at any Markdown heading level, and maps the rule id
to that rule's whole section, in file order.  Fenced code blocks are not
headings and anything outside a rule is ignored.  load(repo, pkg) gives
the rules in force for a package: the working tree file, or the branch's
version when the package owns PATH and that branch has the file.
"""

import os
import re

import package_file
from change_checks import git

PATH = ".planning/spec/SPEC.md"

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_RULE_RE = re.compile(r"^(R\d+):\s+\S")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


class SpecError(Exception):
    """SPEC.md has no rule, or uses a rule id twice."""


def _blank_trailing(lines):
    out = list(lines)
    while out and out[-1].strip() == "":
        out.pop()
    return "\n".join(out)


def parse(text):
    """Return {rule id: rule section} in file order."""
    lines = text.splitlines()
    headings = []
    fence = None
    for index, line in enumerate(lines):
        match = _FENCE_RE.match(line)
        if fence is not None:
            if (
                match
                and match.group(1)[0] == fence[0]
                and len(match.group(1)) >= fence[1]
                and line[match.end():].strip() == ""
            ):
                fence = None
            continue
        if match:
            marker = match.group(1)
            fence = (marker[0], len(marker))
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            rule = _RULE_RE.match(heading.group(2))
            headings.append((index, level, rule.group(1) if rule else None))

    rules = {}
    for position, (index, level, rule_id) in enumerate(headings):
        if rule_id is None:
            continue
        if rule_id in rules:
            raise SpecError("%s: rule id %s is used twice" % (PATH, rule_id))
        end = len(lines)
        for next_index, next_level, _ in headings[position + 1:]:
            if next_level <= level:
                end = next_index
                break
        rules[rule_id] = _blank_trailing(lines[index:end])

    if not rules:
        raise SpecError("%s: no rule headings (R<number>: <name>) found" % PATH)
    return rules


def load(repo, pkg):
    """Return the rules in force for pkg, or {} when there is no file."""
    if package_file.owns(pkg.get("owned_paths", []), PATH) and pkg.get("branch"):
        shown = git(repo, "show", "%s:%s" % (pkg["branch"], PATH))
        if shown.returncode == 0:
            return parse(shown.stdout)

    path = os.path.join(repo, PATH)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return parse(handle.read())
