#!/usr/bin/env python3
"""Build a worker brief for one package from its package file, fragments and skills.

    build_brief.py <repo> <package-id> <implementation|reviewer> --report PATH --out PATH
                   [--fix N] [--findings PATH] [--takes-base] [--readback] [--client]
                   [--roles-dir DIR] [--skills-dir DIR]

The brief is a header written from the package fields (no placeholder
substitution there), with the human's own messages above the contract
(package_file.request; past REQUEST_LIMIT characters only the newest), the
role's fragments from <skills-dir>/deliver-task/fragments
({{id}}, {{base}}, {{report}}, {{repo}}, {{fix_cycle}}, {{findings}} are the only placeholders), then
the sections the role card lists in `brief_sections` (`<skill-id>#<heading>`).

The route (low-risk, medium-risk, high-risk) comes from choose_route.py; it is shown in the header and sets the review
fragments: review-cases.md, then medium-risk gets review-checked.md, high-risk gets review.md (plus
review-full.md for risk tier HIGH), low-risk has no reviewer. The medium-risk route
allows one fix cycle.

`--takes-base` is for an executor that gets a finished branch with the base merged into it,
because the two did not go together: implementation-merge.md comes first.

High-risk implementation (not a --fix cycle or --takes-base) is refused until check_plan.problems is
empty and the ledger .planning/ledger/<ID>.md has a last "## Plan checked" section with
the line `result: match`. `--readback` (reviewer, high-risk only, no --findings) builds
the read-back brief instead of a review brief: header, readback.md, no brief_sections.

`--client` is for a reviewer that a client agent starts: it has no `orch_report` tool, so
review-client.md comes last and names `bm verdict` instead.

A package with a `refactor` block adds a Refactor block to the header (metric, direction,
measure and golden commands), implementation-refactor.md after implementation.md, and
review-refactor.md after the review fragments (not for --readback).

When docs/SPEC.md has rules (spec_rules.py), the header has a Rules that
must keep holding block right after Spec sections, in every kind of brief.

Prints {"brief", "bytes", "skills", "route"} as JSON; the skills are the SKILL.md files to
attach whole. Relative --report, --findings and --out paths are
resolved against <repo>. Any problem: `build_brief: ...` on stderr, exit 2, nothing written.
Defaults: roles dir is this script's directory, skills dir is ../skills.
"""

import argparse
import json
import os
import re
import sys

import change_checks
import check_plan
import checks_record
import choose_route
import merge_package
import package_file
import resolve_skills
import spec_rules

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = ("implementation", "reviewer")
FENCE_RE = re.compile(r"^\s*```")
HEADING_RE = re.compile(r"^(#+)\s+(.*?)\s*$")
REQUEST_LIMIT = 12000
REQUEST_INTRO = ("Every message they wrote before this package was opened, oldest first. The package may cover only "
                 "part of it; the objective and the contract say which part.")
FREE_TEXT_INTRO = "Written before the work started. Where it differs from the human's words or the contract, those win, and the report says so."
PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


class Refuse(Exception):
    pass


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise Refuse(f"cannot read {path}: {exc.strerror}")


def check_route(args, route):
    if args.readback and route != "high-risk":
        raise Refuse("the read-back is only for the high-risk route")
    if args.role == "reviewer" and route == "low-risk":
        raise Refuse(f"package {args.package} is on the low-risk route, which has no reviewer: accept it on the handoff check")
    if args.role == "implementation" and route == "medium-risk" and (args.fix or 0) > 1:
        raise Refuse("the medium-risk route allows one fix cycle; a second failure moves the work to high-risk: write a new package with route: high-risk")


def check_flags(args, pkg):
    same = os.path.normpath(os.path.join(args.repo, args.report)) == os.path.normpath(os.path.join(args.repo, pkg["report"]))
    if args.role == "implementation" and not same:
        raise Refuse(f"--report {args.report} is not the package report {pkg['report']}")
    if args.role == "reviewer" and same:
        raise Refuse("--report is the package report; the review file must be a separate file")
    if args.readback:
        if args.role != "reviewer":
            raise Refuse("--readback is for the reviewer role")
        if args.findings:
            raise Refuse("--readback cannot be combined with --findings")
    if args.takes_base and args.role != "implementation":
        raise Refuse("--takes-base is only for the implementation role")
    if args.fix is not None:
        if args.role != "implementation":
            raise Refuse("--fix is only for the implementation role")
        if not 1 <= args.fix <= 3:
            raise Refuse(f"--fix must be 1, 2 or 3, got {args.fix}")
        if not args.findings:
            raise Refuse("--fix needs --findings")
    elif args.findings and args.role != "reviewer":
        raise Refuse("--findings without --fix is only for the reviewer role")
    if args.findings and not os.path.isfile(os.path.join(args.repo, args.findings)):
        raise Refuse(f"findings file not found: {args.findings}")


def check_list_works(repo):
    """A mistake in the list of checks, or a command that is not there, shows before anyone codes."""
    try:
        missing = change_checks.missing_programs(change_checks.load(repo), repo)
    except change_checks.ListError as exc:
        raise Refuse(f"{change_checks.LIST_RELATIVE}: {exc}")
    if missing:
        raise Refuse(f"{change_checks.LIST_RELATIVE} runs a program that is not there: {'; '.join(missing)}")


def check_plan_done(args, pkg):
    """High-risk implementation needs a sound plan and a read-back that matched."""
    found = check_plan.problems(args.repo, pkg)
    if found:
        raise Refuse("plan check failed: " + "; ".join(found))
    path = os.path.join(args.repo, ".planning", "ledger", f"{pkg['id']}.md")
    checked = [b for h, b in merge_package.sections(read(path) if os.path.isfile(path) else "")
               if h.startswith("Plan checked")]
    if not checked or "result: match" not in (line.strip() for line in checked[-1]):
        raise Refuse(f"high-risk package {pkg['id']} needs a '## Plan checked' ledger section "
                     "with 'result: match' (from the read-back) before implementation")


def scope_of(text):
    fm = resolve_skills.front_matter(text)
    m = re.search(r"^[ \t]+scope:[ \t]*(\S+)", fm, re.MULTILINE)
    return m.group(1).strip("'\"") if m else None


def skill_text(skills_dir, skill_id):
    path = os.path.join(skills_dir, skill_id, "SKILL.md")
    if not os.path.isfile(path):
        raise Refuse(f"missing skill {skill_id}: {path}")
    text = read(path)
    if scope_of(text) == "harness":
        raise Refuse(f"harness skill {skill_id} is never passed to a worker")
    return path, text


def brief_sections(card_path):
    """The `brief_sections:` entries of a role card as (skill-id, heading); '#' splits them."""
    fm = resolve_skills.front_matter(read(card_path))
    m = re.search(r"^brief_sections:\s*\n((?:[ \t]+-[ \t]+.*\n?)+)", fm + "\n", re.MULTILINE)
    entries = []
    for line in m.group(1).splitlines() if m else []:
        item = line.strip()[1:].strip().strip("'\"")
        skill_id, sep, heading = item.partition("#")
        if not sep or not skill_id.strip() or not heading.strip():
            raise Refuse(f"brief_sections entry {item!r} must be <skill-id>#<heading>")
        entries.append((skill_id.strip(), heading.strip()))
    return entries


def copy_section(text, heading, where):
    lines, start, level, fenced = text.splitlines(), None, 0, False
    for i, line in enumerate(lines):
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        m = None if fenced else HEADING_RE.match(line)
        if not m:
            continue
        if start is None:
            if m.group(2) == heading:
                start, level = i, len(m.group(1))
        elif len(m.group(1)) <= level:
            return "\n".join(lines[start:i]).rstrip()
    if start is None:
        raise Refuse(f"heading {heading!r} not found in {where}")
    return "\n".join(lines[start:]).rstrip()


def pick_skills(role, pkg, allowed, skills_dir):
    chosen = allowed
    if role == "implementation" and "skills" in pkg:
        extra = [s for s in pkg["skills"] if s not in allowed]
        if extra:
            raise Refuse(f"package skills not allowed for {role}: {', '.join(extra)}")
        chosen = pkg["skills"]
    return [skill_text(skills_dir, s)[0] for s in chosen]


def bullets(items):
    return "\n".join(f"- {i}" for i in items)


def newest(messages):
    """The newest messages that fit in REQUEST_LIMIT, and always the last one."""
    kept, size = [], 0
    for message in reversed(messages):
        size += len(message)
        if kept and size > REQUEST_LIMIT:
            break
        kept.insert(0, message)
    return kept


def request_block(repo, pkg_id):
    """The header block with the human's messages, or none when no request was saved."""
    messages = package_file.request(repo, pkg_id)
    if not messages:
        return []
    kept = newest(messages)
    parts = [REQUEST_INTRO]
    if len(kept) < len(messages):
        path = os.path.relpath(package_file.request_path(repo, pkg_id), repo)
        parts.append(f"{len(messages) - len(kept)} earlier message(s) are left out here. Read them first: {path} in {repo}.")
    parts += ["\n".join(f"> {line}" if line else ">" for line in m.strip("\n").splitlines()) for m in kept]
    return [("What the human asked for, in their own words", "\n\n".join(parts))]


def rule_section(section):
    heading, sep, body = section.partition("\n")
    heading = re.sub(r"^#{1,6}\s+", "### ", heading, count=1)
    return heading + (sep + body if sep else "")


def header(pkg, role, route, request, readback=False, rules=None):
    kind = "implementation" if role == "implementation" else "read-back" if readback else "review"
    lines = [f"# Package {pkg['id']}: {kind} brief", ""]
    lines += [f"Objective: {pkg['objective']}", f"Risk: {pkg['risk']}", f"Route: {route}", f"Base: {pkg['base']}", f"Branch: {pkg['branch']}"]
    if pkg.get("worktree"):
        lines.append(f"Worktree: {pkg['worktree']}")
    if role == "reviewer":
        lines.append(f"Executor report: {pkg['report']}")
    rows = []
    for c in pkg["contract"]:
        row = f"{c['id']}: {c['claim']} Evidence: {c['evidence']}"
        if c.get("regression_test"):
            row += f" Regression test: `{c['regression_test']}`"
        rows.append(row)
    specs = bullets(pkg["specs"]) if "specs" in pkg else f"None: {pkg['specs_none']}"
    blocks = request + [
        ("Owned paths", bullets(pkg["owned_paths"])),
        ("Protected paths", bullets(pkg.get("protected_paths") or ["none"])),
        ("Contract", bullets(rows)),
        *((title, f"{FREE_TEXT_INTRO}\n\n{pkg[key]}") for title, key in (("Design", "design"), ("Notes", "notes")) if pkg.get(key)),
        ("Checks", bullets([f"`{c}`" for c in pkg["checks"]] or ["none"])),
        ("Spec sections", specs),
    ]
    if rules:
        intro = f"These rules come from {spec_rules.PATH} and hold for this change, whatever it is about."
        blocks.append(("Rules that must keep holding",
                       intro + "\n\n" + "\n\n".join(rule_section(s) for s in rules.values())))
    if pkg.get("tests_may_change"):
        blocks.append(("Tests that may change", bullets(pkg["tests_may_change"])))
    if "refactor" in pkg:
        ref = pkg["refactor"]
        golden = ", ".join(f"`{g}`" for g in ref.get("golden") or []) or "none"
        blocks.append(("Refactor", bullets([
            f"Metric: {ref['metric']} ({ref.get('direction', 'lower')} is better)",
            f"Measure: `{ref['measure']}`",
            f"Golden: {golden}",
        ])))
    return "\n".join(lines) + "".join(f"\n\n## {title}\n{body}" for title, body in blocks)


def fragment(skills_dir, name, values):
    text = read(os.path.join(skills_dir, "deliver-task", "fragments", name))

    def sub(m):
        key = m.group(1)
        if key not in values:
            raise Refuse(f"{name}: unknown placeholder {{{{{key}}}}}")
        if values[key] is None:
            raise Refuse(f"{name}: placeholder {{{{{key}}}}} has no value")
        return values[key]

    return PLACEHOLDER_RE.sub(sub, text).strip("\n")


def fragment_names(args, pkg, route):
    if args.readback:
        return ["readback.md"]
    if args.role == "implementation":
        first = ["implementation-fix.md"] if args.fix else ["implementation-merge.md"] if args.takes_base else []
        return first + ["implementation.md"] + (
            ["implementation-refactor.md"] if "refactor" in pkg else [])
    names = ["review-recheck.md"] if args.findings else []
    names += ["review-cases.md"]
    if route == "medium-risk":
        names += ["review-checked.md"]
    else:
        names += ["review.md"] + (["review-full.md"] if choose_route.needs_full_review(args.repo, pkg) else [])
    names += ["review-refactor.md"] if "refactor" in pkg else []
    return names + (["review-client.md"] if args.client else [])


def build(args):
    if args.role not in ROLES:
        raise Refuse(f"role must be one of {', '.join(ROLES)}, got {args.role!r}")
    try:
        pkg = package_file.load(package_file.find(args.repo, args.package))
        request = request_block(args.repo, pkg["id"])
    except package_file.PackageError as exc:
        raise Refuse("; ".join(exc.problems))
    check_flags(args, pkg)
    if args.readback or (args.role == "implementation" and args.fix is None):
        check_list_works(args.repo)
    try:
        route, reason = choose_route.current(args.repo, pkg)
    except choose_route.RouteError as exc:
        raise Refuse(str(exc))
    check_route(args, route)
    if args.role == "implementation" and route == "high-risk" and not args.fix and not args.takes_base:
        check_plan_done(args, pkg)

    cards = resolve_skills.load_role_cards(args.roles_dir)
    if args.role not in cards:
        raise Refuse(f"no role card for {args.role} in {args.roles_dir}")
    card_path, allowed = cards[args.role]
    skills = pick_skills(args.role, pkg, allowed, args.skills_dir)

    try:
        rules = spec_rules.load(args.repo, pkg)
    except spec_rules.SpecError as exc:
        raise Refuse(str(exc))

    values = {"id": pkg["id"], "base": pkg["base"], "report": args.report, "repo": args.repo, "findings": args.findings,
              "fix_cycle": None if args.fix is None else str(args.fix)}
    parts = [header(pkg, args.role, f"{route} ({reason})", request, args.readback, rules)]
    if args.role == "reviewer" and not args.readback:
        noted = checks_record.load(args.repo, pkg["id"]).get("handoff", {}).get("notes")
        if noted:
            parts.append("## What the checks noted\n" + bullets(noted))
    parts += [fragment(args.skills_dir, n, values) for n in fragment_names(args, pkg, route)]
    for skill_id, heading in [] if args.readback else brief_sections(card_path):
        path, text = skill_text(args.skills_dir, skill_id)
        parts.append(f"<!-- from {skill_id} SKILL.md -->\n" + copy_section(text, heading, path))
    return "\n\n".join(parts) + "\n", [os.path.abspath(p) for p in skills], route


def main(argv):
    ap = argparse.ArgumentParser(prog="build_brief.py", description="Build a worker brief for one package.")
    ap.add_argument("repo")
    ap.add_argument("package")
    ap.add_argument("role")
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fix", type=int)
    ap.add_argument("--findings")
    ap.add_argument("--takes-base", action="store_true")
    ap.add_argument("--readback", action="store_true")
    ap.add_argument("--client", action="store_true")
    ap.add_argument("--roles-dir", default=HERE)
    ap.add_argument("--skills-dir", default=os.path.join(HERE, "..", "skills"))
    args = ap.parse_args(argv)
    try:
        brief, skills, route = build(args)
        out = os.path.abspath(os.path.join(args.repo, args.out))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(brief)
    except Refuse as exc:
        sys.stderr.write(f"build_brief: {exc}\n")
        return 2
    print(json.dumps({"brief": out, "bytes": len(brief.encode()), "skills": skills, "route": route}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
