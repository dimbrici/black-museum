#!/usr/bin/env python3
"""The plan of a package as a form: .planning/ledger/<ID>.plan.md.

    plan_file.py new  <repo> '{"type": "task"|"refactor"|"correction", "replaces": <ID>|null}'
    plan_file.py read <repo> <ID>
    plan_file.py explain <repo> <heading>...

`new` takes the next free id and writes the form, with a heading for everything only a mind can
decide. A correction is filled in from the package it replaces. Prints {"id", "path", "text"}.
`read` prints the request that open_package.py takes. What it cannot read goes along as
`from_plan`, so that one refusal names those lines beside everything that is missing. Of a
correction it passes on only what was changed.

`explain` prints how to write those sections, for a plan that was refused.

What each section wants is said once, in skills/deliver-task/templates/plan-guide.md: the form, a
refusal and a model that lost the form's notes all take it from there.

The text is read by what it can only mean: words after a quote, `high` for high-risk, a check
without its dash and a changed first line are no reason to refuse. A line that could be lost is.
What was asked of `new` is kept beside the form (<ID>.plan-type.json), so the title says nothing.

Text in <!-- --> explains and is not read. "..." is a gap that nobody filled.
Any problem: "plan_file: <problem>" on stderr, exit 2, and nothing is written.
"""

import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import change_checks
import open_package
import package_file
import risk_answers
from open_package import Refuse

USAGE = "usage: plan_file.py new <repo> <request json> | plan_file.py read <repo> <id> | plan_file.py explain <repo> <heading>..."
SUFFIX = ".plan.md"
STARTED = ".plan-type.json"
GUIDE = os.path.join("skills", "deliver-task", "templates", "plan-guide.md")
EXAMPLE = "\n## A filled plan\n"
TYPES = ("task", "refactor", "correction")
GAP = "..."
NO_SPECS = "the repository has no specs"
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
ANSWER = re.compile(r"([^:]+):\s*(yes|no)\b[\s,:;.–—-]*(.*)", re.DOTALL)
QUOTED = re.compile(r'["“](.+)["”]', re.DOTALL)
# `The tests pass: `make test``: the claim names the command that shows it.
SHOWS_ITSELF = re.compile(r".+:\s*`([^`]+\s[^`]+)`\.?")
ROUTE = re.compile(r"(low|medium|high)(?:[ -]risk)?\.?", re.IGNORECASE)
ROW_ID = re.compile(r"([A-Z]+[0-9]+):\s+(.*)", re.DOTALL)
KEYED = re.compile(r"([a-z][a-z ]*):\s*(.*)")
ROW_KEYS = {"shown by": "evidence", "fails today": "regression_test"}
REFACTOR_KEYS = {"gets better": "metric", "measured by": "measure", "better is": "direction", "same output": "golden"}
# The field of the package behind each heading, in the order of the form.
HEADINGS = {
    "Goal": "objective",
    "Risk answers": "risk_answers",
    "Files": "owned_paths",
    "What must be true": "contract",
    "Design": "design",
    "Specs": "specs",
    "Checks": "checks",
    "Refactor": "refactor",
    "Must not change": "protected_paths",
    "Tests that may change": "tests_may_change",
    "Route": "route",
    "Skills": "skills",
    "Notes": "notes",
}
OPTIONAL = ("Must not change", "Tests that may change", "Route", "Skills")
FREE_TEXT = ("Design", "Notes")


def path_of(repo, pkg_id):
    return os.path.join(open_package.ledger_dir(repo), pkg_id + SUFFIX)


def started_path(repo, pkg_id):
    return os.path.join(open_package.ledger_dir(repo), pkg_id + STARTED)


# --- the guide ----------------------------------------------------------------------------------


def guide():
    """{heading: what the guide says about it}."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", GUIDE)
    parts = load(path).split(EXAMPLE)[0].split("\n## ")[1:]
    return {heading: body.strip() for heading, _, body in (part.partition("\n") for part in parts)}


def explain(headings):
    told = guide()
    return "\n\n".join(f"## {heading}\n{told[heading]}" for heading in headings if heading in told)


# --- writing the form ---------------------------------------------------------------------------


def note(*lines):
    return "<!-- " + "\n     ".join(lines) + " -->"


def one_line(text):
    return " ".join(str(text).split())


def bullets(values):
    return "\n".join(f"- {one_line(v)}" for v in values)


def answers_body(answers, questions):
    lines = []
    for name, ask in ({q.name: q.ask for q in questions} | risk_answers.SIMPLE).items():
        given = answers.get(name) or {}
        quote = f' "{one_line(given["quote"])}"' if given.get("quote") else ""
        lines += [note(ask), f"- {name}: {given.get('answer', GAP)}{quote}"]
    return "\n".join(lines)


def rows_body(rows):
    lines = []
    for row in rows or [{"claim": GAP, "evidence": GAP}]:
        name = f"{row['id']}: " if row.get("id") else ""
        lines += [f"- {name}{one_line(row['claim'])}", f"  shown by: {one_line(row['evidence'])}"]
        if row.get("regression_test"):
            lines.append(f"  fails today: {one_line(row['regression_test'])}")
    return "\n".join(lines)


def refactor_body(block):
    block = block or {"metric": GAP, "measure": GAP}
    lines = []
    for key, field in REFACTOR_KEYS.items():
        values = block.get(field) or []
        lines += [f"{key}: {one_line(v)}" for v in (values if isinstance(values, list) else [values])]
    return "\n".join(lines)


def specs_body(fields):
    return f"none: {one_line(fields['specs_none'])}" if "specs_none" in fields else bullets(fields.get("specs") or [GAP])


def has_specs(repo):
    return bool(glob.glob(os.path.join(repo, ".planning", "specs", "**", "*.md"), recursive=True))


def checks_note(repo, commands):
    if commands:
        return note("These commands of the repository run anyway, when they concern the files: " + "; ".join(commands),
                    "Add others that must pass, or leave this empty.")
    if open_package.last_merged(repo):
        return note("Leave this empty to run the commands of the package merged last.")
    return note("The repository names no commands of its own, so give at least one, such as the test command.")


def sections(repo, kind, fields):
    """[(heading, text)] of the form, without the guide's words. `fields` are those of the package a correction starts from."""
    questions = open_package.from_list(change_checks.load_questions, repo)
    commands = [c.run for c in open_package.from_list(change_checks.load_commands, repo)]
    extra = [c for c in fields.get("checks") or [] if c not in commands]
    found = [
        ("Goal", one_line(fields.get("objective") or GAP)),
        ("Risk answers", answers_body(fields.get("risk_answers") or {}, questions)),
        ("Files", bullets(fields.get("owned_paths") or [GAP])),
        ("What must be true", rows_body(fields.get("contract"))),
        ("Design", fields.get("design") or ""),
    ]
    if has_specs(repo) or "specs" in fields:
        found.append(("Specs", specs_body(fields)))
    found.append(("Checks", f"{checks_note(repo, commands)}\n{bullets(extra)}".rstrip()))
    if kind == "refactor" or fields.get("refactor"):
        found.append(("Refactor", refactor_body(fields.get("refactor"))))
    for heading in OPTIONAL:
        value = fields.get(HEADINGS[heading])
        if value:
            found.append((heading, bullets(value) if isinstance(value, list) else one_line(value)))
    found.append(("Notes", fields.get("notes") or ""))
    return found


def form(repo, pkg_id, kind, old=None):
    title = f"correction of {old['id']}" if old else kind
    told = guide()
    intro = note(f"Fill in every {GAP} and keep the headings. Then call bm_next with id {pkg_id}.",
                 f"How to write each section, and a whole filled plan: .planning/orch/{GUIDE}",
                 "Only when needed, add one of these headings; that page says how: " + ", ".join(f"`## {h}`" for h in OPTIONAL) + ".")
    body = "\n\n".join(f"## {heading}\n\n{note(*told[heading].splitlines())}\n{text}".rstrip() for heading, text in sections(repo, kind, old or {}))
    return f"# {pkg_id}: {title}\n\n{intro}\n\n{body}\n"


def new(repo, request):
    kind, replaces = request.get("type"), request.get("replaces")
    if kind not in TYPES:
        raise Refuse(f"type must be one of {', '.join(TYPES)}")
    if (kind == "correction") != bool(replaces):
        raise Refuse("a correction needs replaces, the id of the package it corrects; the other types do not take it")
    old = open_package.replaced_package(repo, replaces) if replaces else None
    os.makedirs(open_package.ledger_dir(repo), exist_ok=True)
    while True:
        pkg_id = open_package.next_id(repo)
        text = form(repo, pkg_id, kind, old)
        try:
            open_package.write_new(path_of(repo, pkg_id), text)
        except FileExistsError:
            continue  # another session took the number meanwhile
        with open(started_path(repo, pkg_id), "w", encoding="utf-8") as fh:
            json.dump({"type": kind, "replaces": replaces}, fh)
        return {"id": pkg_id, "path": os.path.relpath(path_of(repo, pkg_id), repo), "text": text}


# --- reading it back ----------------------------------------------------------------------------


def unquoted(text):
    """The text without the backticks around it."""
    text = text.strip()
    return text[1:-1].strip() if len(text) > 2 and text[0] == text[-1] == "`" and "`" not in text[1:-1] else text


def bullet(line):
    found = re.match(r"\s*[-*]\s+(.*)", line)
    return found.group(1).strip() if found else None


class Reader:
    """Reads the text under one heading. `problems` gets every line that says nothing we know."""

    def __init__(self, repo, heading, problems):
        self.repo, self.heading, self.problems = repo, heading, problems

    def wrong(self, line, wanted):
        self.problems.append(f"## {self.heading}: cannot read `{line.strip()}`; {wanted}")

    def commands(self, lines):
        """Every line is one, so a lost dash is no reason to refuse it."""
        return self.items([line if bullet(line) else f"- {line.strip()}" for line in lines])

    def route(self, lines):
        said = self.text(lines)
        known = ROUTE.fullmatch(said.strip("`*") if said else "")
        return f"{known.group(1).lower()}-risk" if known else said

    def free_text(self, lines):
        said = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        return "" if said == GAP else said

    def text(self, lines):
        said = " ".join(line.strip() for line in lines)
        return None if said == GAP else said or None

    def items(self, lines, wanted="write one entry per line, each after `- `"):
        found = []
        for line in lines:
            item = bullet(line)
            if item is None:
                self.wrong(line, wanted)
            elif item != GAP:
                found.append(unquoted(item))
        return found

    def paths(self, lines):
        wanted = "write one path per line, each after `- `, and nothing else"
        # A line that is one word can only be a path, so a lost dash is no reason to refuse it.
        found = self.items([line if bullet(line) or len(line.split()) != 1 else f"- {line.strip()}" for line in lines], wanted)
        for path in found:
            if re.search(r"\s", path) and not os.path.exists(os.path.join(self.repo, path)):
                self.wrong(path, wanted)
        return found

    def answers(self, lines):
        found = {}
        for item in self.items(lines):
            said = ANSWER.fullmatch(item)
            if said:
                name, answer, quote = said.groups()
                marked = QUOTED.search(quote)
                quote = (marked.group(1) if marked else quote).strip().strip("\"'“”`").strip()
                found[name.strip(" `*")] = {"answer": answer, **({"quote": quote} if answer == "yes" and quote else {})}
            elif not item.endswith(f": {GAP}"):
                self.wrong(item, 'write `<name>: no` or `<name>: yes "the words"`')
        return found

    def rows(self, lines):
        found, last = [], None
        for line in lines:
            item, keyed = bullet(line), KEYED.fullmatch(line.strip())
            if item is not None and not line[0].isspace():
                named = ROW_ID.fullmatch(item)
                found.append({"id": named.group(1), "claim": named.group(2)} if named else {"claim": item})
                last = "claim"
            elif found and keyed and keyed.group(1) in ROW_KEYS:
                last = ROW_KEYS[keyed.group(1)]
                found[-1][last] = unquoted(keyed.group(2)) if last == "regression_test" else keyed.group(2)
            elif found and line[0].isspace() and not keyed and last != "regression_test":
                found[-1][last] += " " + line.strip()
            else:
                self.wrong(line, "write `- <what will be true>`, and below it `  shown by: <what shows it>`")
        rows = [row for row in found if row["claim"] != GAP]
        for row in rows:
            shown = SHOWS_ITSELF.fullmatch(row["claim"])
            if shown and "evidence" not in row:
                row["evidence"] = shown.group(1)
            if row.get("evidence") in (None, "", GAP):
                self.problems.append(f"## {self.heading}: `{row['claim']}` has no line `  shown by: <a test, a command or an output>`")
                row["evidence"] = GAP
        return rows

    def refactor(self, lines):
        found = {}
        for line in lines:
            keyed = KEYED.fullmatch(bullet(line) or line.strip())
            field = REFACTOR_KEYS.get(keyed.group(1)) if keyed else None
            value = unquoted(keyed.group(2)) if keyed else ""
            if not field:
                self.wrong(line, "the lines start with " + ", ".join(f"`{key}:`" for key in REFACTOR_KEYS))
            elif field == "golden":
                found.setdefault("golden", []).append(value)
            elif value != GAP:
                found[field] = value
        return found

    def specs(self, lines):
        said = re.fullmatch(r"(?:[-*]\s+)?none:\s*(.*)", self.text(lines) or "", re.DOTALL)
        return {"specs_none": said.group(1)} if said else {"specs": self.items(lines)}

    def field(self, lines):
        """{field: value} for this heading."""
        field = HEADINGS[self.heading]
        if self.heading in FREE_TEXT:
            return {field: self.free_text(lines)}
        lines = [line for line in lines if line.strip()]
        if field == "specs":
            return self.specs(lines)
        read = {"risk_answers": self.answers, "contract": self.rows, "refactor": self.refactor, "owned_paths": self.paths,
                "protected_paths": self.paths, "tests_may_change": self.paths, "checks": self.commands, "skills": self.commands,
                "route": self.route}
        return {field: read.get(field, self.text)(lines)}


def heading_of(line):
    """The heading as the form writes it, whatever its case and whatever was added in brackets."""
    said = line[3:].strip()
    plain = re.sub(r"\s*\(.*\)$", "", said).rstrip(":").lower()
    return next((heading for heading in HEADINGS if heading.lower() == plain), said)


def split(text):
    """{heading: its lines}. A heading of the writer's own goes with its text to the notes, which are
    free, so nothing that was thought of gets lost or refused. Text above the first heading is under None, without the title."""
    found, heading, own = {None: []}, None, []
    for line in COMMENT.sub("", text).splitlines():
        if line.startswith("## "):
            heading = heading_of(line)
            if heading not in HEADINGS:
                own.append(heading)
                heading = "Notes"
                found.setdefault(heading, []).extend(["", f"### {own[-1]}"])
            found.setdefault(heading, [])
        elif heading is not None:
            found[heading].append(line.rstrip())
        elif line.strip() and not line.startswith("# "):
            found[None].append(line.rstrip())
    return found, own


def fields_of(repo, text, expected):
    """(fields, problems, own headings) of a form that should have the `expected` headings."""
    found, own = split(text)
    problems = [f"`{line.strip()}` stands under no heading" for line in found.pop(None)]
    problems += [f"the heading `## {heading}` is missing; put it back" for heading in expected if heading not in found]
    fields = {}
    for heading, lines in found.items():
        fields.update(Reader(repo, heading, problems).field(lines))
    return fields, problems, own


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise Refuse(f"cannot read {path}: {exc.strerror}") from exc


def read(repo, pkg_id):
    text = load(path_of(repo, pkg_id))
    started = json.loads(load(started_path(repo, pkg_id)))
    replaces = started["replaces"]
    old = open_package.replaced_package(repo, replaces) if replaces else None
    before = sections(repo, started["type"], old or {})
    fields, problems, own = fields_of(repo, text, [heading for heading, _ in before if heading not in FREE_TEXT])
    said = {"from_plan": problems, "told": [f"bm does not act on `## {heading}`; it went to the notes, which the worker and the reviewer read" for heading in own]}
    if not old:
        # A gap stays out, so that opening names it. An empty list of checks is an answer.
        fields = {k: v for k, v in fields.items() if v or k == "checks"}
        if not has_specs(repo) and "specs" not in fields:
            fields.setdefault("specs_none", NO_SPECS)
        return {"id": pkg_id, **fields, **said}
    unchanged, *_ = fields_of(repo, form(repo, pkg_id, "correction", old), [])
    changed = {k: [] if v is None else v for k, v in fields.items() if v != unchanged.get(k)}
    return {"id": pkg_id, "replaces": replaces, **changed, **said}


def main(argv):
    try:
        if len(argv) == 3 and argv[0] == "new":
            print(json.dumps(new(os.path.abspath(argv[1]), json.loads(argv[2]))))
        elif len(argv) == 3 and argv[0] == "read":
            print(json.dumps(read(os.path.abspath(argv[1]), argv[2])))
        elif len(argv) > 2 and argv[0] == "explain":
            print(explain(argv[2:]))
        else:
            sys.stderr.write(USAGE + "\n")
            return 2
    except (Refuse, package_file.PackageError) as exc:
        for problem in exc.problems:
            sys.stderr.write(f"plan_file: {problem}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
