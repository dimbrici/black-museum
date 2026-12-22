#!/usr/bin/env python3
"""The checks on a finished change, and the list that says which ones run.

The list is .planning/orch/roles/checks.yaml. It is seeded once from framework/roles/checks.yaml
and is then the human's to edit: delete a line to turn a check off, change its `then` to change
what a finding leads to. The guard refuses edits to it by agents, and it is read from the main
tree, so a branch cannot loosen the checks that judge it. Without the file every check is on.

    checks:
      - use: owned        # a check named below
        then: refuse      # refuse: the change is not ready; note: the finding is only printed

A check reports what it found and never decides what that leads to; no check reads another's
result, so their order does not matter. The checks marked `refuse` all run, even after one
fails. Those marked `note` run only when nothing was refused, because a refused change comes back.

  claims    every contract id appears in the report as a whole word
  specs     specs_none is ok. Otherwise each spec ref's file exists in the repo,
            its heading (if given) is a Markdown heading line in that file, and
            the report has a "Spec coverage" heading whose section (up to the
            next heading of the same or higher level) mentions every ref: the
            heading text, or the path when there is none
  tests-kept
            the branch diff does not delete test files (test_*.py, *_test.py,
            *_test.go, *.test.*, *.spec.*, or any tests/, test/, __tests__/
            path), add skip/xfail/only markers on any added line, or remove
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
  battery   (staged change only) every command of the package's `checks` passes in the
            staged tree. A worker's battery runs at the merge.
  metrics   check_metrics.py records the CRAP and duplication deltas; a finding is new CRAP
            above 10 or new duplication. Shape, not correctness, so it ships as a note.

claims and specs read the worker's report, so they do not run on a staged change.
"""

import os
import re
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

LIST_RELATIVE = os.path.join(".planning", "orch", "roles", "checks.yaml")
OUTCOMES = ("refuse", "note")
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
    missing = [c["id"] for c in pkg["contract"] if not re.search(rf"\b{re.escape(c['id'])}\b", report_text)]
    if missing:
        return False, "report does not mention " + ", ".join(missing)
    return True, f"{len(pkg['contract'])} contract id(s) mentioned"


def _heading_re(text):
    return re.compile(rf"^#{{1,6}}\s+{re.escape(text)}\s*#*\s*$", re.MULTILINE)


def spec_section(report_text):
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
            return "\n".join(body)
    return None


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
    res = git(repo, "diff", "--name-only", f"{pkg['base']}...{pkg['branch']}")
    if res.returncode != 0:
        return None
    return [line for line in res.stdout.splitlines() if line]


TEST_NAME_RE = re.compile(r"(^test_.*\.py|_test\.py|_test\.go|\.test\.[^/]*|\.spec\.[^/]*)\Z")
TEST_DIRS = ("tests", "test", "__tests__")
SKIP_RE = re.compile(
    r"@pytest\.mark\.skip|@pytest\.mark\.xfail|pytest\.skip\(|@unittest\.skip|self\.skipTest\("
    r"|(?<![\w.])(?:it|test|describe|t)\.skip\(|(?<![\w.])x(?:it|describe)\("
    r"|@Disabled|#\[ignore\]|\.only\("
)
ASSERT_TOKENS = ("assert", "expect(", "self.assert", "t.equal", "t.ok")


def is_test_path(path):
    parts = path.split("/")
    return bool(TEST_NAME_RE.search(parts[-1])) or any(d in TEST_DIRS for d in parts[:-1])


def _diff_lines(pkg, repo):
    """Yield (path, lineno, sign, text) for each added or removed line."""
    diff = git(repo, "diff", "-U0", "--no-color", "--no-renames", f"{pkg['base']}...{pkg['branch']}")
    if diff.returncode != 0:
        return None
    out, cur, old, new = [], None, 0, 0
    for line in diff.stdout.splitlines():
        if line.startswith(("+++ b/", "--- a/")):
            cur = line[6:]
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


def _name_status(pkg, repo):
    res = git(repo, "diff", "--name-status", "--no-renames", f"{pkg['base']}...{pkg['branch']}")
    if res.returncode != 0:
        return None
    rows = []
    for line in res.stdout.splitlines():
        status, _, path = line.partition("\t")
        if path:
            rows.append((status[:1], path))
    return rows


def check_tests_kept(pkg, repo):
    rows = _name_status(pkg, repo)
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
    rows = _name_status(pkg, repo)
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
    diff = git(repo, "diff", "-U0", "--no-color", f"{pkg['base']}...{pkg['branch']}")
    cur, lineno = None, 0
    for line in diff.stdout.splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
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
                return False, f"`{cmd}` " + ("times out" if code is None else f"exits {code}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return True, f"{len(pkg['checks'])} command(s) pass"


def _metrics(change):
    if change.staged:
        result, lines = check_metrics.measure_staged(change.repo, *change.staged)
    else:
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


# What the checks look at. `staged` is None for a worker's branch, else the (head, commit, tree)
# of check_metrics.staged_commit; pkg's base and branch are then that head and commit.
Change = namedtuple("Change", "pkg repo report_text staged", defaults=(None, None))

# run(change) -> (ok, detail) or CannotRun; `applies` is false when there is nothing to look at.
Check = namedtuple("Check", "run then applies", defaults=(lambda change: True,))

BUILT_IN = {
    "claims": Check(lambda c: check_claims(c.pkg, c.report_text), "refuse", lambda c: not c.staged),
    "specs": Check(lambda c: check_specs(c.pkg, c.repo, c.report_text), "refuse", lambda c: not c.staged),
    "tests-kept": Check(lambda c: check_tests_kept(c.pkg, c.repo), "refuse"),
    "regression": Check(
        lambda c: check_regression(c.pkg, c.repo),
        "refuse",
        lambda c: any(row.get("regression_test") for row in c.pkg["contract"]),
    ),
    "baseline": Check(lambda c: check_baseline.check(c.pkg, c.repo), "refuse", lambda c: "refactor" in c.pkg),
    "owned": Check(lambda c: check_owned(c.pkg, c.repo), "refuse"),
    "secrets": Check(lambda c: check_secrets(c.pkg, c.repo), "refuse"),
    "battery": Check(lambda c: check_battery(c.pkg, c.repo), "refuse", lambda c: bool(c.staged)),
    "metrics": Check(_metrics, "note"),
}


def default_list():
    return [(name, check.then) for name, check in BUILT_IN.items()]


def parse(text):
    """The list as [(name, then)]; ListError names the first mistake."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ListError(f"invalid YAML: {str(exc).splitlines()[0]}") from exc
    if not isinstance(data, dict) or set(data) != {"checks"} or not isinstance(data["checks"], list):
        raise ListError("must hold `checks:` with a list, and nothing else")
    listed = []
    for number, entry in enumerate(data["checks"], 1):
        if not isinstance(entry, dict) or set(entry) != {"use", "then"}:
            raise ListError(f"entry {number} must be a mapping with `use` and `then`, and nothing else")
        name, then = entry["use"], entry["then"]
        if not isinstance(name, str) or name not in BUILT_IN:
            raise ListError(f"entry {number}: no built-in check {name!r} (there are {', '.join(BUILT_IN)})")
        if then not in OUTCOMES:
            raise ListError(f"entry {number}: `then` must be {' or '.join(OUTCOMES)}, got {then!r}")
        if name in dict(listed):
            raise ListError(f"entry {number}: {name!r} is listed twice")
        listed.append((name, then))
    return listed


def load(repo):
    """The repo's list, or every check with its shipped outcome when it has no file."""
    try:
        with open(os.path.join(repo, LIST_RELATIVE), encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return default_list()
    except (OSError, ValueError) as exc:
        raise ListError(f"cannot be read: {exc}") from exc
    return parse(text)


def switched_off(listed):
    return [name for name in BUILT_IN if name not in dict(listed)]


def _applying(listed, outcome, change):
    return [(name, BUILT_IN[name]) for name, then in listed if then == outcome and BUILT_IN[name].applies(change)]


def refusals(listed, change):
    """[(name, (ok, detail))] of the refusing checks. CannotRun carries the check's name."""
    results = []
    for name, check in _applying(listed, "refuse", change):
        try:
            results.append((name, check.run(change)))
        except CannotRun as exc:
            raise CannotRun(f"check '{name}' could not run: {exc}") from exc
    return results


def notes(listed, change):
    """[(name, detail)] of the noting checks; one that cannot run is a note too."""
    found = []
    for name, check in _applying(listed, "note", change):
        try:
            found.append((name, check.run(change)[1]))
        except CannotRun as exc:
            found.append((name, str(exc)))
    return found
