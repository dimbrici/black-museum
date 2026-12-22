#!/usr/bin/env python3
"""Handoff check: is package <ID> ready for review?

    check_report.py <repo> <ID> [--re-review] [--no-agent]
    check_report.py <repo> <ID> --staged

Prints one line per check, "ok|FAIL <name>: <detail>", then "check_report: ready"
(exit 0) or "check_report: not ready (<n> failed)" (exit 1). Exit 2 for usage
or package-file errors.

--staged is the correctness floor for the Orchestrator's fast track: the staged changes in the
main tree, as a throwaway commit on HEAD, against HEAD, with package <ID>'s rules. It refuses
(exit 2) a package whose route is not low-risk. It runs tests-kept, regression, baseline, owned
and secrets as below, plus `checks`: every command of the package battery passes in the staged
tree. Like regression and baseline, the battery runs in a `git archive` export, so it sees only
committed or staged files: nothing untracked or ignored (installed dependencies, build output). It ends "check_report: staged change passes" (exit 0) or
"check_report: staged change fails (<n> failed)" (exit 1), and records the result as "gate"
(PASS or FAIL, with the tree sha as its commit) in .planning/ledger/fast-track.checks.json,
which the guard reads before a fast-track commit. Nothing staged: "check_report: nothing
staged" (exit 2).

On "ready" it records the branch head in .planning/ledger/<ID>.checks.json (checks_record.py),
which merge_package.py requires.

Checks:
  result    report exists and is non-empty; `<report>.result.json` (written by
            the session when the worker stopped) has kind="implementation" and outcome="ready"; no
            BLOCKED / NOT IMPLEMENTED in the report text (case-sensitive)
  commit    branch has commits not on base, and the result's head_sha matches
            the branch head (full sha or a prefix of at least 7 characters)
  clean     the package worktree (or the repo) has no uncommitted or untracked files
  agent     unless --no-agent or no executor: `herdr agent get <executor>` says
            idle/done, or agent_not_found. HERDR_BIN overrides the herdr binary.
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
  re-review (only with --re-review) the report has an "Addressed findings" heading
            line (any level of #, case-insensitive)

When every check passes (in either mode), check_metrics.py records the CRAP and duplication
deltas and a "note metrics" line says what it found. These measure shape, not correctness: they
never fail a check and never move the package to another route.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_baseline
import check_metrics
import checks_record
import choose_route
import package_file

USAGE = "usage: check_report.py <repo> <ID> [--re-review] [--no-agent] | check_report.py <repo> <ID> --staged"
BANNED = ("BLOCKED", "NOT IMPLEMENTED")
MIN_SHA = 7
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


def abs_dir(repo, path):
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(repo, path))


def check_result(pkg, report_text, worker_result, result_err):
    if report_text is None:
        return False, f"report not found: {pkg['report']}"
    if not report_text.strip():
        return False, "report is empty"
    if worker_result is None:
        return False, result_err or f"result file not found for {pkg['report']}"
    if worker_result.get("kind") != "implementation":
        return False, f"result kind is '{worker_result.get('kind')}', expected 'implementation'"
    outcome = worker_result.get("outcome")
    if outcome != "ready":
        reason = worker_result.get("reason")
        extra = f" ({reason})" if isinstance(reason, str) and reason.strip() else ""
        return False, f"result outcome is '{outcome}', not 'ready'{extra}"
    for word in BANNED:
        if word in report_text:
            return False, f"report contains '{word}'"
    return True, "implementation result is ready"


def check_commit(pkg, repo, worker_result):
    base, branch = pkg["base"], pkg["branch"]
    head = git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}")
    if head.returncode != 0:
        return False, f"branch {branch} does not exist"
    count = git(repo, "rev-list", "--count", f"{base}..{branch}")
    if count.returncode != 0:
        return False, f"cannot compare {base}..{branch}"
    if int(count.stdout.strip()) == 0:
        return False, f"{branch} has no commits beyond {base}"
    sha = head.stdout.strip()
    given = worker_result.get("head_sha") if isinstance(worker_result, dict) else None
    if not isinstance(given, str) or not given.strip():
        return False, f"result does not name the head {sha[:MIN_SHA]}"
    given = given.strip()
    if len(given) < MIN_SHA:
        return False, f"result head_sha '{given}' is shorter than {MIN_SHA} characters"
    if not sha.startswith(given):
        return False, f"result head_sha {given[:MIN_SHA]} does not match branch head {sha[:MIN_SHA]}"
    return True, f"{branch} at {sha[:MIN_SHA]}, matched by result"


def check_clean(wt):
    res = git(wt, "status", "--porcelain", *package_file.STATUS_PATHSPEC)
    if res.returncode != 0:
        return False, f"git status failed in {wt}"
    if res.stdout.strip():
        n = len(res.stdout.splitlines())
        return False, f"{n} uncommitted path(s) in {wt}"
    return True, "no uncommitted changes"


def check_agent(name):
    herdr = os.environ.get("HERDR_BIN", "herdr")
    try:
        res = subprocess.run([herdr, "agent", "get", name], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"herdr not usable: {exc}"

    def parse(text):
        try:
            return json.loads(text)
        except ValueError:
            return None

    if res.returncode == 0:
        agent = ((parse(res.stdout) or {}).get("result") or {}).get("agent") if isinstance(parse(res.stdout), dict) else None
        if not isinstance(agent, dict):
            return False, f"herdr printed no agent: {(res.stdout or res.stderr).strip() or '(no output)'}"
        status = agent.get("agent_status")
        if status in ("idle", "done"):
            return True, f"{name} is {status}"
        return False, f"{name} is {status}"
    for text in (res.stderr, res.stdout):
        obj = parse(text)
        if isinstance(obj, dict) and (obj.get("error") or {}).get("code") == "agent_not_found":
            return True, f"{name} is gone"
    return False, f"herdr agent get exited {res.returncode}: {(res.stderr or res.stdout).strip() or '(no output)'}"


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


def check_re_review(report_text):
    if report_text and re.search(r"^#+\s*addressed findings\b", report_text, re.IGNORECASE | re.MULTILINE):
        return True, "Addressed findings section present"
    return False, "report has no 'Addressed findings' heading"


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


def metrics_note(result, lines):
    """One line for what check_metrics recorded; it is a note, never a check."""
    if result == "MEASURED" and not lines:
        return "no new CRAP above 10, no new duplication"
    if result == "MEASURED":
        return f"{len(lines)} new finding(s): " + "; ".join(lines)
    return f"not measured: {lines[0]}"


def diff_checks(pkg, repo):
    """tests-kept, and regression when a contract row has a regression_test."""
    results = [("tests-kept", check_tests_kept(pkg, repo))]
    if any(row.get("regression_test") for row in pkg["contract"]):
        results.append(("regression", check_regression(pkg, repo)))
    return results


def print_results(results):
    for name, (ok, detail) in results:
        print(f"{'ok' if ok else 'FAIL'} {name}: {detail}")
    return sum(not ok for _, (ok, _) in results)


def main_staged(pkg, repo):
    try:
        route = choose_route.choose(pkg)[0]
    except choose_route.RouteError as exc:
        print(f"check_report: {exc}")
        return 2
    if route != "low-risk":
        print(f"check_report: package {pkg['id']} is on the {route} route; the fast track takes only low-risk work")
        return 2
    head, commit, tree = check_metrics.staged_commit(repo)
    if head is None:
        print(f"check_report: {commit}")
        return 2
    staged = dict(pkg, base=head, branch=commit)
    results = diff_checks(staged, repo)
    if "refactor" in pkg:
        results.append(("baseline", check_baseline.check(staged, repo)))
    results += [
        ("owned", check_owned(staged, repo)),
        ("secrets", check_secrets(staged, repo)),
        ("checks", check_battery(staged, repo)),
    ]
    failed = print_results(results)
    if failed:
        findings = [f"{name}: {detail}" for name, (ok, detail) in results if not ok]
        checks_record.record(repo, check_metrics.TREE_ID, "gate", commit=tree, result="FAIL", findings=findings)
        print(f"check_report: staged change fails ({failed} failed)")
        return 1
    # Metrics first: if they are cut off, no PASS is left behind for the guard to trust.
    note = metrics_note(*check_metrics.measure_staged(repo, head, commit, tree))
    checks_record.record(repo, check_metrics.TREE_ID, "gate", commit=tree, result="PASS", findings=[])
    print("note metrics: " + note)
    print("check_report: staged change passes")
    return 0


def main(argv):
    flags = {a for a in argv if a.startswith("--")}
    pos = [a for a in argv if not a.startswith("--")]
    allowed = {"--staged"} if "--staged" in flags else {"--re-review", "--no-agent"}
    if len(pos) != 2 or flags - allowed:
        sys.stderr.write(USAGE + "\n")
        return 2
    repo, pkg_id = os.path.abspath(pos[0]), pos[1]
    try:
        pkg = package_file.load(package_file.find(repo, pkg_id))
    except package_file.PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"check_report: {p}\n")
        return 2
    if "--staged" in flags:
        return main_staged(pkg, repo)

    report_path = abs_dir(repo, pkg["report"])
    try:
        with open(report_path, encoding="utf-8") as fh:
            report_text = fh.read()
    except OSError:
        report_text = None
    worker_result, result_err = checks_record.read_worker_result(report_path)
    wt = abs_dir(repo, pkg["worktree"]) if pkg.get("worktree") else repo

    results = [
        ("result", check_result(pkg, report_text, worker_result, result_err)),
        ("commit", check_commit(pkg, repo, worker_result)),
        ("clean", check_clean(wt)),
    ]
    if "--no-agent" not in flags and pkg.get("executor"):
        results.append(("agent", check_agent(pkg["executor"])))
    results += [
        ("claims", check_claims(pkg, report_text)),
        ("specs", check_specs(pkg, repo, report_text)),
    ]
    results += diff_checks(pkg, repo)
    if "refactor" in pkg:
        results.append(("baseline", check_baseline.check(pkg, repo)))
    results += [
        ("owned", check_owned(pkg, repo)),
        ("secrets", check_secrets(pkg, repo)),
    ]
    if "--re-review" in flags:
        results.append(("re-review", check_re_review(report_text)))

    failed = print_results(results)
    if failed:
        print(f"check_report: not ready ({failed} failed)")
        return 1
    # Metrics first: if they are cut off, no handoff record is left behind for the merge to trust.
    result, lines = check_metrics.check(pkg, repo)
    head = checks_record.branch_head(repo, pkg["branch"])
    if head:
        checks_record.record(repo, pkg_id, "handoff", commit=head)
    if result is not None:
        print("note metrics: " + metrics_note(result, lines))
    print("check_report: ready")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
