#!/usr/bin/env python3
"""The checks on a finished change, and the list that says which ones run.

The list is .planning/orch/roles/checks.yaml. It is seeded once from framework/roles/checks.yaml
and is then the human's to edit. The guard refuses edits to it by agents, and it is read from the
main tree, so a branch cannot loosen the checks that judge it. Without the file every built-in
check is on.

    questions:                                     # asked before anyone codes (risk_answers.py)
      - {name: money, ask: "Does it change what a customer pays?", risk: HIGH}
    checks:
      - use: owned                                 # a check named below
        then: refuse
      - use: touches                               # the paths where a mistake costs most
        paths: [.github/workflows/, src/auth/]
        then: raise medium-risk
      - run: python3 .planning/checks/sql.py       # the human's own command
        then: note

`then` is what a finding leads to. refuse: the change is not ready. raise <route>: the package goes
on, on at least that route. note: the finding is only printed. A check reports what it found and
never decides what that leads to; no check reads another's result, so their order does not matter.
The checks that refuse or raise all run, even after one fails. Those marked `note` run only when
nothing was refused, because a refused change comes back.

  claims    every contract id, or `request` without a contract, appears in the report as a whole word
  specs     specs_none is ok. Otherwise each spec ref's file exists in the repo,
            its heading (if given) is a Markdown heading line in that file, and
            the report has a "Spec coverage" heading whose section (up to the
            next heading of the same or higher level) mentions every ref: the
            heading text, or the path when there is none
  tests-kept
            the branch diff does not delete test files (test_*.py, *_test.py,
            *_test.go, *.test.*, *.spec.*, conftest.py, or any path in a folder
            named tests, test, __tests__, *_tests or *-tests), add skip/xfail/only markers on any added line, or remove
            more assertion lines than it adds in a test file. Paths matching
            the package's tests_may_change globs are exempt.
  regression
            (only when a contract row has regression_test) for each such row
            the command, run in the base tree plus the branch's added or
            changed test files, must fail; run in the branch head tree it
            must pass. 600s limit per run.
  baseline  (only when the package has a refactor block) check_baseline.py: the
            checks and golden commands behave the same on base and head, and
            the metric is strictly better on the head
  owned     every file changed on branch (base...branch) is owned and not protected
  secrets   no added secret file, no added line holding a secret (file:line only)
  battery   every command of the package's `checks` passes in a copy of the branch, without
            untracked and ignored files. The merge runs them again, on the merged code.
  one-file  (only at risk LOW) the program changed in one file. Tests, .md, .rst and .txt files do
            not count. The task was taken as simple because it changes one place; more files say it was not.
  metrics   check_metrics.py records the CRAP and duplication deltas; a finding is new CRAP
            above 10 or new duplication. Shape, not correctness, so it ships as a note.
  touches   (listed with `paths`, any number of times) finds every changed file under those
            paths: a folder, a file, or a glob as in owned_paths. With `then: raise <route>` a
            package whose owned_paths can reach them is on that route from the start (see open_package)

A `run` command is run with bash in a copy of the finished code, without its Git history, and gets
one JSON object on stdin: package, repo (the main folder), base and head (commits), files (changed,
deleted ones included), package_file, and report. Exit 0 means nothing found, 1 means findings, one
per line of output, and anything else means it could not run. The command's own files belong in
.planning/checks/: the copy gets the main tree's version of that folder, never the branch's.
"""

import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections import namedtuple

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_baseline
import check_metrics
import package_file
import risk_answers

LIST_RELATIVE = os.path.join(".planning", "orch", "roles", "checks.yaml")
SCRIPTS_RELATIVE = os.path.join(".planning", "checks")
RAISES = {f"raise {route}": route for route in package_file.ROUTES[1:]}
OUTCOMES = ("refuse", *RAISES, "note")
MAX_FINDINGS = 10
SECRET_LINE = [
    re.compile(p)
    for p in (
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"AKIA[0-9A-Z]{16}",
        r"gh[pousr]_[A-Za-z0-9]{36,}",
        r"xox[baprs]-[A-Za-z0-9-]{10,}",
        r"sk-[A-Za-z0-9]{20,}",
    )
]
SAFE_ENV_SUFFIX = {"example", "sample", "template", "dist"}
SECRET_NAMES = {".netrc", ".pgpass", ".pypirc", ".npmrc", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
SECRET_EXTS = (".pem", ".key", ".p12", ".pfx")


def is_secret_path(path):
    name = os.path.basename(path.rstrip("/")).lower()
    if not name:
        return False
    if name == ".env":
        return True
    if name.startswith(".env."):
        return name[5:] not in SAFE_ENV_SUFFIX
    return name in SECRET_NAMES or name.endswith(SECRET_EXTS)


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=False)


def check_claims(pkg, report_text):
    if report_text is None:
        return False, "no report"
    ids = package_file.claim_ids(pkg)
    missing = [i for i in ids if not re.search(rf"\b{re.escape(i)}\b", report_text)]
    if missing:
        return False, "report does not mention " + ", ".join(missing)
    return True, f"{len(ids)} claim id(s) mentioned"


def _heading_re(text):
    return re.compile(rf"^#{{1,6}}\s+{re.escape(text)}\s*#*\s*$", re.MULTILINE)


def spec_section(report_text):
    """The text of every 'Spec coverage' section, or None. After a fix there can be two: the
    fixing worker's and the one from the report before it."""
    found = None
    lines = report_text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+Spec coverage\b", line, re.IGNORECASE)
        if m:
            level = len(m.group(1))
            body = []
            for nxt in lines[i + 1 :]:
                h = re.match(r"^(#{1,6})\s", nxt)
                if h and len(h.group(1)) <= level:
                    break
                body.append(nxt)
            found = "\n".join([*([found] if found is not None else []), *body])
    return found


def check_specs(pkg, repo, report_text):
    if report_text is None:
        return False, "no report"
    if "specs_none" in pkg:
        return True, f"none: {pkg['specs_none']}"
    refs = package_file.spec_refs(pkg)
    for path, heading in refs:
        full = os.path.join(repo, path)
        if not os.path.isfile(full):
            return False, f"spec file not found: {path}"
        if heading:
            with open(full, encoding="utf-8", errors="replace") as fh:
                if not _heading_re(heading).search(fh.read()):
                    return False, f"no heading '{heading}' in {path}"
    section = spec_section(report_text)
    if section is None:
        return False, "report has no 'Spec coverage' heading"
    missing = [heading or path for path, heading in refs if (heading or path) not in section]
    if missing:
        return False, "Spec coverage section does not mention " + ", ".join(missing)
    return True, f"{len(refs)} spec ref(s) covered"


def delta_files(pkg, repo):
    rows = package_file.changed(repo, pkg["base"], pkg["branch"])
    return None if rows is None else [path for _, path in rows]


TEST_NAME_RE = re.compile(r"(^test_.*\.py|^conftest\.py|_test\.py|_test\.go|\.test\.[^/]*|\.spec\.[^/]*)\Z")
TEST_DIR_RE = re.compile(r"(tests?|__tests__|.+[_-]tests)\Z")
SKIP_RE = re.compile(
    r"@pytest\.mark\.skip|@pytest\.mark\.xfail|pytest\.skip\(|@unittest\.skip|self\.skipTest\("
    r"|(?<![\w.])(?:it|test|describe|t)\.skip\(|(?<![\w.])x(?:it|describe)\("
    r"|@Disabled|#\[ignore\]|\.only\("
)
ASSERT_TOKENS = ("assert", "expect(", "self.assert", "t.equal", "t.ok")


def is_test_path(path):
    parts = path.split("/")
    return bool(TEST_NAME_RE.search(parts[-1])) or any(TEST_DIR_RE.match(d) for d in parts[:-1])


def _header_path(line):
    """The path in a "--- a/x" or "+++ b/x" line of a diff, None for /dev/null. Git ends a name
    that holds a space with a tab, and writes one with other special characters as "b/caf\\303\\251"."""
    name = line[4:].rstrip("\t")
    if name.startswith('"'):
        raw = name[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
        name = raw.encode("latin-1", "replace").decode("utf-8", errors="replace")
    return name[2:] if name.startswith(("a/", "b/")) else None


def _diff_lines(pkg, repo):
    """Yield (path, lineno, sign, text) for each added or removed line."""
    diff = git(repo, "-c", "core.quotePath=true", "diff", "-U0", "--no-color", "--no-renames", f"{pkg['base']}...{pkg['branch']}")
    if diff.returncode != 0:
        return None
    out, cur, old, new = [], None, 0, 0
    for line in diff.stdout.splitlines():
        if line.startswith(("+++ ", "--- ")) and _header_path(line):
            cur = _header_path(line)
        elif line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            old, new = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        elif line.startswith("+") and cur:
            out.append((cur, new, "+", line[1:]))
            new += 1
        elif line.startswith("-") and cur:
            out.append((cur, old, "-", line[1:]))
            old += 1
    return out


def check_tests_kept(pkg, repo):
    rows = package_file.changed(repo, pkg["base"], pkg["branch"])
    lines = _diff_lines(pkg, repo)
    if rows is None or lines is None:
        return False, f"cannot diff {pkg['base']}...{pkg['branch']}"
    exempt = pkg.get("tests_may_change") or []
    hits = []
    for status, path in rows:
        if status == "D" and is_test_path(path) and not package_file.owns(exempt, path):
            hits.append(f"{path} (deleted test)")
    removed, added = {}, {}
    for path, lineno, sign, text in lines:
        if package_file.owns(exempt, path):
            continue
        if sign == "+" and SKIP_RE.search(text):
            hits.append(f"{path}:{lineno} (skip marker)")
        if is_test_path(path) and any(tok in text for tok in ASSERT_TOKENS):
            counts = added if sign == "+" else removed
            counts[path] = counts.get(path, 0) + 1
    for path in sorted(removed):
        if removed[path] > added.get(path, 0):
            hits.append(f"{path} (assertions removed: {removed[path]}, added: {added.get(path, 0)})")
    if hits:
        return False, "; ".join(hits)
    return True, "no tests deleted, skipped or weakened"


def _regression_row(pkg, repo, row, tests):
    cmd = row["regression_test"]
    sides = []
    for side, rev, copy in (("base", pkg["base"], True), ("head", pkg["branch"], False)):
        tmp = tempfile.mkdtemp(prefix="regression-")
        try:
            if not check_baseline.export_tree(repo, rev, tmp):
                return f"{row['id']}: cannot export {rev}"
            if copy:
                for path in tests:
                    blob = subprocess.run(
                        ["git", "-C", repo, "show", f"{pkg['branch']}:{path}"], capture_output=True, check=False
                    )
                    if blob.returncode != 0:
                        return f"{row['id']}: cannot read {path} from {pkg['branch']}"
                    dest = os.path.join(tmp, path)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with open(dest, "wb") as fh:
                        fh.write(blob.stdout)
            code = check_baseline.run_in(cmd, tmp)[0]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if code is None:
            return f"{row['id']}: timed out on {side}"
        sides.append(code)
    if sides[0] == 0:
        return f"{row['id']}: passes on base, should fail"
    if sides[1] != 0:
        return f"{row['id']}: fails on head"
    return None


def check_regression(pkg, repo):
    rows = package_file.changed(repo, pkg["base"], pkg["branch"])
    if rows is None:
        return False, f"cannot diff {pkg['base']}...{pkg['branch']}"
    tests = [p for st, p in rows if st in ("A", "M") and is_test_path(p)]
    problems, good = [], []
    for row in pkg["contract"]:
        if not row.get("regression_test"):
            continue
        bad = _regression_row(pkg, repo, row, tests)
        if bad:
            problems.append(bad)
        else:
            good.append(f"{row['id']}: fails on base, passes on head")
    if problems:
        return False, "; ".join(problems)
    return True, "; ".join(good)


def check_owned(pkg, repo):
    files = delta_files(pkg, repo)
    if files is None:
        return False, f"cannot diff {pkg['base']}...{pkg['branch']}"
    protected = pkg.get("protected_paths") or []
    bad = [f for f in files if not package_file.owns(pkg["owned_paths"], f) or package_file.owns(protected, f)]
    if bad:
        return False, "outside contract: " + ", ".join(bad)
    return True, f"{len(files)} file(s), all owned"


def check_secrets(pkg, repo):
    files = delta_files(pkg, repo)
    if files is None:
        return False, f"cannot diff {pkg['base']}...{pkg['branch']}"
    hits = [f"{f} (secret file name)" for f in files if is_secret_path(f)]
    diff = git(repo, "-c", "core.quotePath=true", "diff", "-U0", "--no-color", f"{pkg['base']}...{pkg['branch']}")
    cur, lineno = None, 0
    for line in diff.stdout.splitlines():
        if line.startswith("+++ "):
            cur = _header_path(line)
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) if m else 0
        elif line.startswith("+") and cur:
            if any(p.search(line[1:]) for p in SECRET_LINE):
                hits.append(f"{cur}:{lineno}")
            lineno += 1
    if hits:
        return False, "possible secret at " + ", ".join(hits)
    return True, "none found"


def check_battery(pkg, repo):
    """Every command of the package battery passes in the head tree."""
    tmp = tempfile.mkdtemp(prefix="battery-")
    try:
        if not check_baseline.export_tree(repo, pkg["branch"], tmp):
            return False, f"cannot export {pkg['branch']}"
        for cmd in pkg["checks"]:
            code = check_baseline.run_in(cmd, tmp)[0]
            if code != 0:
                return False, f"`{cmd}` {check_baseline.exit_text(code)} in a copy of the committed files"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return True, f"{len(pkg['checks'])} command(s) pass"


NOTES = (".md", ".rst", ".txt")


def check_one_file(pkg, repo):
    files = delta_files(pkg, repo)
    if files is None:
        return False, f"cannot diff {pkg['base']}...{pkg['branch']}"
    program = sorted(f for f in files if not is_test_path(f) and not f.lower().endswith(NOTES))
    if len(program) > 1:
        return False, f"{len(program)} program files changed: {', '.join(program[:MAX_FINDINGS])}"
    return True, "at most one program file changed"


def _metrics(change):
    result, lines = check_metrics.check(change.pkg, change.repo)
    if result != "MEASURED":
        raise CannotRun(f"not measured: {lines[0]}")
    if lines:
        return False, f"{len(lines)} new finding(s): " + "; ".join(lines)
    return True, "no new CRAP above 10, no new duplication"


class CannotRun(Exception):
    """The check has no answer: neither a pass nor a finding."""


class ListError(Exception):
    pass


# What the checks look at.
Change = namedtuple("Change", "pkg repo report_text", defaults=(None,))

# run(change) -> (ok, detail) or CannotRun; `applies` is false when there is nothing to look at.
Check = namedtuple("Check", "run then applies", defaults=(lambda change: True,))

BUILT_IN = {
    "claims": Check(lambda c: check_claims(c.pkg, c.report_text), "refuse"),
    "specs": Check(lambda c: check_specs(c.pkg, c.repo, c.report_text), "refuse"),
    "tests-kept": Check(lambda c: check_tests_kept(c.pkg, c.repo), "refuse"),
    "regression": Check(
        lambda c: check_regression(c.pkg, c.repo),
        "refuse",
        lambda c: any(row.get("regression_test") for row in c.pkg["contract"]),
    ),
    "baseline": Check(lambda c: check_baseline.check(c.pkg, c.repo), "refuse", lambda c: "refactor" in c.pkg),
    "owned": Check(lambda c: check_owned(c.pkg, c.repo), "refuse"),
    "secrets": Check(lambda c: check_secrets(c.pkg, c.repo), "refuse"),
    "battery": Check(lambda c: check_battery(c.pkg, c.repo), "refuse"),
    "one-file": Check(lambda c: check_one_file(c.pkg, c.repo), "raise medium-risk", lambda c: c.pkg["risk"] == "LOW"),
    "metrics": Check(_metrics, "note"),
}


# One line of the list. `name` is what a report calls it; `check` is what it runs; only touches has `paths`.
Entry = namedtuple("Entry", "name then check command paths", defaults=(None, None))

# What one check found, and the outcome its entry gives a finding.
Finding = namedtuple("Finding", "name ok detail then")


def _folders(paths):
    return tuple(p.rstrip("/") + "/" for p in paths)


def may_touch(paths, owned):
    """Whether a package that owns `owned` may change something under `paths`. An owned folder or
    pattern counts when the two can overlap, so the answer is never a wrong no."""
    return any(_overlap(path, own) for path in paths for own in owned)


def _covers_prefix(pattern, folder):
    """True when a path matching `pattern` can be inside the literal `folder`."""
    pattern_segments = pattern.split("/")
    folder_segments = folder.split("/")
    seen = set()

    def walk(i, j):
        if j == len(folder_segments):
            return True
        if i == len(pattern_segments) or (i, j) in seen:
            return False
        seen.add((i, j))
        segment = pattern_segments[i]
        if segment == "**":
            return walk(i + 1, j) or walk(i, j + 1)
        return fnmatch.fnmatchcase(folder_segments[j], segment) and walk(i + 1, j + 1)

    return walk(0, 0)


def _overlap(path, own):
    if own.startswith(_folders([path])) or package_file.owns([path], own):
        return True
    fixed = re.split(r"[*?]", own)[0]  # what every file under `own` starts with
    start = re.split(r"[*?]", path)[0]
    start = start if start != path else _folders([path])[0]
    if fixed == own and not own.endswith("/"):
        # A literal entry names a file or a folder: a path overlaps it when it is inside it.
        return _covers_prefix(path, own)
    return start.startswith(fixed) or fixed.startswith(start)


def touches(paths):
    folders = _folders(paths)

    def run(change):
        files = delta_files(change.pkg, change.repo)
        if files is None:
            raise CannotRun(f"cannot diff {change.pkg['base']}...{change.pkg['branch']}")
        hits = [f for f in files if f.startswith(folders) or package_file.owns(paths, f)]
        return not hits, _listed(hits) if hits else "none of these paths changed"

    return Check(run, None)


def _listed(lines):
    more = len(lines) - MAX_FINDINGS
    return "; ".join(lines[:MAX_FINDINGS]) + (f"; and {more} more" if more > 0 else "")


def own_command(command):
    return Check(lambda change: _run_command(command, change), None)


def _facts(change):
    """What a command is told about the change, as the JSON object it reads on stdin."""
    pkg, repo = change.pkg, change.repo
    base = git(repo, "merge-base", pkg["base"], pkg["branch"])
    head = git(repo, "rev-parse", "--verify", "-q", f"{pkg['branch']}^{{commit}}")
    files = delta_files(pkg, repo)
    if base.returncode or head.returncode or files is None:
        raise CannotRun(f"cannot compare {pkg['base']} with {pkg['branch']}")
    return {
        "package": pkg["id"],
        "repo": repo,
        "base": base.stdout.strip(),
        "head": head.stdout.strip(),
        "files": files,
        "package_file": package_file.find(repo, pkg["id"]),
        "report": os.path.normpath(os.path.join(repo, pkg["report"])),
    }


def _run_command(command, change):
    facts = _facts(change)
    copy = tempfile.mkdtemp(prefix="check-")
    try:
        if not check_baseline.export_tree(change.repo, facts["head"], copy):
            raise CannotRun(f"cannot export {facts['head']}")
        _use_main_scripts(change.repo, copy)
        res = subprocess.run(
            ["bash", "-c", command], cwd=copy, input=json.dumps(facts), capture_output=True,
            text=True, errors="replace", check=False, timeout=check_baseline.RUN_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise CannotRun(f"no answer after {check_baseline.RUN_TIMEOUT} s") from exc
    finally:
        shutil.rmtree(copy, ignore_errors=True)
    if res.returncode == 0:
        return True, "nothing found"
    said = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    if res.returncode == 1 and said:
        return False, _listed(said)
    # A crash in many languages also exits 1, but prints no finding: that is not an answer.
    errors = [line.strip() for line in res.stderr.splitlines() if line.strip()]
    raise CannotRun(f"exits {res.returncode}" + (" and prints no finding" if res.returncode == 1 else "")
                    + (f": {errors[-1]}" if errors else ""))


def _use_main_scripts(repo, copy):
    """Put the main tree's scripts in the copy, in place of any the branch brought along."""
    ours, theirs = os.path.join(repo, SCRIPTS_RELATIVE), os.path.join(copy, SCRIPTS_RELATIVE)
    if os.path.islink(theirs) or os.path.isfile(theirs):
        os.remove(theirs)
    shutil.rmtree(theirs, ignore_errors=True)
    if os.path.isdir(ours):
        shutil.copytree(ours, theirs)


def default_list():
    return [Entry(name, check.then, check) for name, check in BUILT_IN.items()]


# A command that packages have to pass; `paths` is None when that is every package.
Command = namedtuple("Command", "run paths", defaults=(None,))


def _settings(text):
    """The file as a dict: `commands` as Command and `questions` as Question entries, `checks` as
    written. ListError names the first mistake in the shape, a command or a question."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ListError(f"invalid YAML: {str(exc).splitlines()[0]}") from exc
    if not isinstance(data, dict) or set(data) - {"commands", "questions"} != {"checks"} or not isinstance(data["checks"], list):
        raise ListError("must hold `checks:` with a list, may hold `commands:` and `questions:`, and nothing else")
    questions = _questions(data["questions"]) if "questions" in data else list(risk_answers.QUESTIONS)
    return {**data, "commands": _commands(data.get("commands", [])), "questions": questions}


def _questions(value):
    if not isinstance(value, list):
        raise ListError("`questions` must be a list")
    questions = []
    for number, item in enumerate(value, 1):
        try:
            question = _question(item)
            if question.name in [*risk_answers.SIMPLE, *(q.name for q in questions)]:
                raise ListError(f"{question.name!r} is taken")
        except ListError as exc:
            raise ListError(f"`questions` entry {number}: {exc}") from exc
        questions.append(question)
    return questions


def _question(item):
    if not isinstance(item, dict) or set(item) != set(risk_answers.Question._fields):
        raise ListError("must hold `name`, `ask` and `risk`, and nothing else")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", str(item["name"])):
        raise ListError(f"`name` must be lowercase letters, digits and _, got {item['name']!r}")
    if not isinstance(item["ask"], str) or len(item["ask"].strip().splitlines()) != 1:
        raise ListError("`ask` must be a question on one line")
    if item["risk"] not in risk_answers.RISKS[1:]:
        raise ListError(f"`risk` must be MEDIUM or HIGH, got {item['risk']!r}")
    return risk_answers.Question(item["name"], item["ask"].strip(), item["risk"])


def _commands(value):
    if not isinstance(value, list):
        raise ListError("`commands` must be a list")
    commands = []
    for number, item in enumerate(value, 1):
        try:
            if not isinstance(item, dict):
                commands.append(Command(_command(item)))
            elif set(item) == {"run", "paths"}:
                commands.append(Command(_command(item["run"]), _paths(item["paths"])))
            else:
                raise ListError("must be a command, or hold `run` and `paths` and nothing else")
        except ListError as exc:
            raise ListError(f"`commands` entry {number}: {exc}") from exc
    return commands


def parse_commands(text):
    """The commands that packages of the repository have to pass, as Command entries."""
    return _settings(text)["commands"]


def parse_questions(text):
    """The repository's own risk questions, or the default ones when the file has no `questions`."""
    return _settings(text)["questions"]


def parse(text):
    """The list as entries; ListError names the first mistake."""
    listed = []
    for number, item in enumerate(_settings(text)["checks"], 1):
        try:
            entry = _entry(item)
            # touches may repeat, because each set of paths can lead to another route.
            if entry.name != "touches" and entry.name in [e.name for e in listed]:
                raise ListError(f"{entry.name!r} is listed twice")
        except ListError as exc:
            raise ListError(f"entry {number}: {exc}") from exc
        listed.append(entry)
    return listed


def _entry(item):
    keys = set(item) if isinstance(item, dict) else set()
    if keys == {"use", "paths", "then"} and item["use"] == "touches":
        name, check, command = "touches", touches(_paths(item["paths"])), None
    elif keys == {"run", "then"}:
        name = command = _command(item["run"])
        check = own_command(command)
    elif keys == {"use", "then"}:
        name, command = item["use"], None
        if name == "touches":
            raise ListError("touches needs `paths`")
        if not isinstance(name, str) or name not in BUILT_IN:
            raise ListError(f"no built-in check {name!r} (there are {', '.join([*BUILT_IN, 'touches'])})")
        check = BUILT_IN[name]
    else:
        raise ListError("must hold `use` or `run`, and `then` (and `paths` for touches), and nothing else")
    if item["then"] not in OUTCOMES:
        raise ListError(f"`then` must be one of {', '.join(OUTCOMES)}, got {item['then']!r}")
    return Entry(name, item["then"], check, command, item.get("paths"))


def _paths(value):
    """Paths that could never match a changed file are a mistake, not a rule that finds nothing."""
    if not isinstance(value, list) or not value:
        raise ListError("`paths` must be a list with at least one path")
    for path in value:
        if not isinstance(path, str) or not path.strip("/") or path != path.strip():
            raise ListError(f"`paths` holds {path!r}, which is not a path")
        if path.startswith("/") or {".", ".."} & set(path.split("/")):
            raise ListError(f"`paths` holds {path!r}; write it relative to the repository, without . or ..")
    return value


def _command(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip().splitlines()) > 1:
        raise ListError("`run` must be a command on one line")
    return value.strip()


def _read(repo):
    """The text of the repo's file, or None when it has none."""
    try:
        with open(os.path.join(repo, LIST_RELATIVE), encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ListError(f"cannot be read: {exc}") from exc


def load(repo):
    """The repo's list, or every built-in check with its shipped outcome when it has no file."""
    text = _read(repo)
    return default_list() if text is None else parse(text)


def load_commands(repo):
    text = _read(repo)
    return [] if text is None else parse_commands(text)


def load_questions(repo):
    text = _read(repo)
    return list(risk_answers.QUESTIONS) if text is None else parse_questions(text)


def switched_off(listed):
    names = [entry.name for entry in listed]
    return [name for name in BUILT_IN if name not in names]


def missing_programs(listed, repo):
    """Listed commands whose program is not there, so that this shows before anyone codes. A
    noting check is left out: when it cannot run, that is only a note."""
    return [e.name for e in listed if e.command and e.then != "note" and not _is_there(e.command, repo)]


def _is_there(command, repo):
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    for word in words:
        if word.startswith(SCRIPTS_RELATIVE + "/") and not os.path.exists(os.path.join(repo, word)):
            return False
    program = next((w for w in words if not re.match(r"[A-Za-z_]\w*=", w)), "")
    if re.search(r"[^\w./+-]", program):
        return True  # shell syntax, such as a subshell: only running it can tell
    if "/" in program:
        return os.path.exists(os.path.join(repo, program))
    found = subprocess.run(["bash", "-c", 'command -v -- "$1"', "bash", program], capture_output=True, check=False)
    return found.returncode == 0


def deciding(listed, change):
    """What the checks that refuse or raise found. CannotRun carries the check's name."""
    results = []
    for entry in listed:
        if entry.then == "note" or not entry.check.applies(change):
            continue
        try:
            results.append(Finding(entry.name, *entry.check.run(change), entry.then))
        except CannotRun as exc:
            raise CannotRun(f"check '{entry.name}' could not run: {exc}") from exc
    return results


def before_work(listed, owned):
    """What the `touches` entries say about a package that may change `owned`, before there is a change."""
    findings = []
    for entry in listed:
        near = [path for path in entry.paths or [] if may_touch([path], owned)]
        findings.append(Finding("may touch", not near, ", ".join(near), entry.then))
    return findings


def raised(findings):
    """(route, reasons) of the highest route the findings ask for, or (None, [])."""
    asked = [(RAISES[f.then], f) for f in findings if not f.ok and f.then in RAISES]
    if not asked:
        return None, []
    route = max((r for r, _ in asked), key=package_file.ROUTES.index)
    return route, [f"{f.name}: {f.detail}" for r, f in asked if r == route]


def notes(listed, change):
    """[(name, detail)] of the noting checks; one that cannot run is a note too."""
    found = []
    for entry in listed:
        if entry.then != "note" or not entry.check.applies(change):
            continue
        try:
            found.append((entry.name, entry.check.run(change)[1]))
        except CannotRun as exc:
            found.append((entry.name, f"could not run: {exc}" if entry.command else str(exc)))
    return found
