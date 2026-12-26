"""The editable list of checks on a finished change (change_checks.py and roles/checks.yaml)."""

import json
import os
import re
import shutil
import sys

import pytest
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, commit_all, git, write, write_package
from test_check_report import GOOD_REPORT, KeptEnv

sys.path.insert(0, HELPERS_DIR)
import change_checks
import checks_record
import risk_answers

SHIPPED = os.path.join(HELPERS_DIR, "..", "roles", "checks.yaml")
AWS_KEY = "key = 'AKIA" + "ABCDEFGHIJKLMNOP'\n"
CRAP_ON_HEAD = """if grep -q bad src/a.py; then
echo '{:entries [{:name "f", :namespace "m", :crap 20.0}]}' > .metrics/crap.edn
else echo '{:entries []}' > .metrics/crap.edn; fi"""


@pytest.fixture
def kept(tmp_path):
    return KeptEnv(str(tmp_path))


def set_list(repo, text):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), text)


def listing(**then):
    """The shipped list with some checks left out (None) or given another `then`."""
    entries = {name: check.then for name, check in change_checks.BUILT_IN.items()} | then
    lines = [f"  - use: {name}\n    then: {value}\n" for name, value in entries.items() if value]
    return "checks:\n" + "".join(lines) if lines else "checks: []\n"


# ---- one planted fault per check: refused with the check listed, let through without it ----


def fault_claims(env):
    sha = git(env.repo, "rev-parse", "pkg/T1").stdout.strip()
    env.write_report(GOOD_REPORT.replace("C1 holds: a works.", "It works.").format(sha=sha), sha=sha)


def fault_specs(env):
    env.set_specs('specs: [".planning/specs/s.md#Feature Z"]')


def fault_regression(env):
    env.reg("true")


def fault_baseline(env):
    env.write_pkg("refactor:\n  metric: lines\n  measure: 'echo 4'\n")


FAULTS = {
    "claims": fault_claims,
    "specs": fault_specs,
    "tests-kept": lambda env: env.on_branch(delete=["tests/test_a.py"]),
    "regression": fault_regression,
    "baseline": fault_baseline,
    "owned": lambda env: env.on_branch(files=[("other.txt", "x\n")]),
    "secrets": lambda env: env.on_branch(files=[("src/a.py", AWS_KEY)]),
}


@pytest.mark.parametrize("name", FAULTS)
def test_a_planted_fault_is_refused_until_its_check_leaves_the_list(kept, name):
    FAULTS[name](kept)
    kept.assert_fail(name)

    set_list(kept.repo, listing(**{name: None}))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout + res.stderr
    assert f" {name}:" not in res.stdout
    assert f"note checks off: {name}\n" in res.stdout


def test_a_red_battery_is_refused_until_its_check_leaves_the_list(kept):
    write_package(kept.repo, "T1", text=BASE_PKG.format(id="T1", report=kept.report).replace('["true"]', '["exit 3"]'))
    res = kept.run_check()
    assert res.returncode == 1
    assert "FAIL battery: `exit 3` exits 3" in res.stdout

    set_list(kept.repo, listing(battery=None))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "note checks off: battery\n" in res.stdout


def test_every_built_in_check_has_a_planted_fault():
    assert set(FAULTS) | {"battery", "metrics", "one-file"} == set(change_checks.BUILT_IN)


# ---- the list decides what a finding leads to ----


def test_a_check_turned_into_a_note_reports_and_lets_the_change_through(kept):
    FAULTS["owned"](kept)
    set_list(kept.repo, listing(owned="note"))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "note owned: outside contract: other.txt\n" in res.stdout


def test_metrics_turned_into_refuse_blocks_new_findings(kept):
    kept.set_tools(crapper=CRAP_ON_HEAD)
    kept.on_branch(files=[("src/a.py", "bad = 1\n")])
    set_list(kept.repo, listing(metrics="refuse"))
    res = kept.assert_fail("metrics")
    assert "1 new finding(s): crap: m f 20.0 (new)" in res.stdout


def test_a_refusing_check_that_cannot_run_stops_with_its_name(kept):
    os.remove(os.path.join(kept.bin, "crapper"))
    if shutil.which("crapper", path=os.environ["PATH"]):
        pytest.skip("a real crapper is installed")
    set_list(kept.repo, listing(metrics="refuse"))
    res = kept.run_check()
    assert res.returncode == 2, res.stdout
    assert "check_report: check 'metrics' could not run: not measured: crapper is not installed" in res.stderr


def test_the_order_of_the_list_does_not_change_the_outcome(kept):
    FAULTS["owned"](kept)
    names = [f"  - use: {n}\n    then: {c.then}\n" for n, c in change_checks.BUILT_IN.items()]
    set_list(kept.repo, "checks:\n" + "".join(names))
    forward = kept.run_check()
    set_list(kept.repo, "checks:\n" + "".join(reversed(names)))
    backward = kept.run_check()
    assert forward.returncode == backward.returncode == 1
    assert sorted(forward.stdout.splitlines()) == sorted(backward.stdout.splitlines())


def test_checks_that_ask_whether_the_work_is_finished_cannot_be_removed(kept):
    set_list(kept.repo, "checks: []\n")
    os.remove(kept.report)
    res = kept.run_check()
    assert res.returncode == 1
    assert "FAIL result:" in res.stdout


# ---- where the list comes from ----


def test_without_a_file_every_check_is_on(kept):
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "checks off" not in res.stdout


def test_the_shipped_file_is_the_default_list():
    with open(SHIPPED, encoding="utf-8") as fh:
        shipped = fh.read()
    assert change_checks.parse(shipped) == change_checks.default_list(), "shape or outcome differs"


def test_the_shipped_questions_are_the_default_ones():
    with open(SHIPPED, encoding="utf-8") as fh:
        assert change_checks.parse_questions(fh.read()) == list(risk_answers.QUESTIONS)


def test_a_list_without_questions_asks_the_default_ones_and_an_empty_one_asks_none():
    assert change_checks.parse_questions("checks: []\n") == list(risk_answers.QUESTIONS)
    assert change_checks.parse_questions("questions: []\nchecks: []\n") == []


def test_the_shipped_file_names_no_command_yet():
    with open(SHIPPED, encoding="utf-8") as fh:
        assert change_checks.parse_commands(fh.read()) == []


@pytest.mark.parametrize(
    "path, owned, may",
    [
        ("src/", "src/a.py", True),
        ("src", "src/a.py", True),
        ("src/", "src2/a.py", False),
        ("src", "src2.py", False),
        ("src/a/", "src/", True),
        ("src/a.py", "src/", True),
        ("src/a/", "src/b/", False),
        ("package.json", "package.json", True),
        ("package.json", "docs/", False),
        ("src/*.py", "src/a.py", True),
        ("src/*.py", "src/a.ts", False),
        ("src/auth/login.py", "src/auth", True),
        ("src/auth", "src/auth", True),
        ("src/authz/x.py", "src/auth", False),
        ("src/authz", "src/auth", False),
        ("src/a/", "src/**/x.py", True),
        ("src/a/", "docs/*.md", False),
        ("src/**/x.py", "src/a/", True),
        ("src/a.py", "**/*.py", True),
    ],
)
def test_whether_work_on_the_owned_paths_may_touch_a_path(path, owned, may):
    assert change_checks.may_touch([path], ["other/", owned]) is may


def test_literal_owned_folder_overlaps_wildcard_paths_into_it():
    assert change_checks.may_touch(["src/*/login.py"], ["src/auth"])
    assert change_checks.may_touch(["*/auth/login.py"], ["src/auth"])
    assert change_checks.may_touch(["src/a?th/x"], ["src/auth"])
    assert change_checks.may_touch(["src/auth/login.py"], ["src/auth"])
    assert change_checks.may_touch(["src/**/x.py"], ["src/auth"])
    assert not change_checks.may_touch(["*.lock"], ["m.py"])
    assert not change_checks.may_touch(["docs/*/x"], ["src"])
    assert not change_checks.may_touch(["src/*/login.py"], ["lib/auth"])
    assert not change_checks.may_touch(["src/authz/x.py"], ["src/auth"])


def test_the_branch_cannot_loosen_the_list(kept):
    kept.on_branch(files=[("other.txt", "x\n")])
    git(kept.repo, "checkout", "-q", "pkg/T1")
    set_list(kept.repo, "checks: []\n")
    git(kept.repo, "add", "-f", change_checks.LIST_RELATIVE)
    git(kept.repo, "commit", "-q", "-m", "loosen the list")
    git(kept.repo, "checkout", "-q", "main")
    sha = git(kept.repo, "rev-parse", "pkg/T1").stdout.strip()
    kept.write_report(GOOD_REPORT.format(sha=sha), sha=sha)
    assert not os.path.exists(os.path.join(kept.repo, change_checks.LIST_RELATIVE))
    res = kept.run_check()
    assert res.returncode == 1
    assert "FAIL owned:" in res.stdout


@pytest.mark.parametrize(
    "text, problem",
    [
        ("checks: [\n", "invalid YAML"),
        ("", "must hold `checks:`"),
        ("checks: owned\n", "must hold `checks:`"),
        ("check: []\n", "must hold `checks:`"),
        ("checks: []\nextra: 1\n", "must hold `checks:`"),
        ("commands: [make test]\n", "must hold `checks:`"),
        ("commands: make test\nchecks: []\n", "`commands` must be a list"),
        ("commands: ['']\nchecks: []\n", "`commands` entry 1: `run` must be a command on one line"),
        ("commands: [a, 1]\nchecks: []\n", "`commands` entry 2: `run` must be a command on one line"),
        ("commands: [{run: a}]\nchecks: []\n", "`commands` entry 1: must be a command, or hold `run` and `paths` and nothing else"),
        ("commands: [{run: a, paths: [b], then: note}]\nchecks: []\n", "`commands` entry 1: must be a command, or hold"),
        ("commands: [{run: a, paths: []}]\nchecks: []\n", "`commands` entry 1: `paths` must be a list with at least one path"),
        ("commands: [{run: a, paths: [/b]}]\nchecks: []\n", "`commands` entry 1: `paths` holds '/b'; write it relative"),
        ("questions: clock\nchecks: []\n", "`questions` must be a list"),
        ("questions: [{name: a, ask: b}]\nchecks: []\n", "`questions` entry 1: must hold `name`, `ask` and `risk`, and nothing else"),
        ("questions: [{name: A b, ask: b, risk: HIGH}]\nchecks: []\n", "`questions` entry 1: `name` must be"),
        ("questions: [{name: a, ask: '', risk: HIGH}]\nchecks: []\n", "`questions` entry 1: `ask` must be a question on one line"),
        ("questions: [{name: a, ask: b, risk: LOW}]\nchecks: []\n", "`questions` entry 1: `risk` must be MEDIUM or HIGH, got 'LOW'"),
        ("questions: [{name: one_place, ask: b, risk: HIGH}]\nchecks: []\n", "`questions` entry 1: 'one_place' is taken"),
        ("questions: [{name: a, ask: b, risk: HIGH}, {name: a, ask: c, risk: HIGH}]\nchecks: []\n", "`questions` entry 2: 'a' is taken"),
        ("checks: [owned]\n", "entry 1: must hold `use` or `run`, and `then`"),
        ("checks: [{use: owned}]\n", "entry 1: must hold `use` or `run`, and `then`"),
        ("checks: [{use: owned, then: refuse, paths: [a]}]\n", "entry 1: must hold `use` or `run`, and `then`"),
        ("checks: [{use: ownd, then: refuse}]\n", "entry 1: no built-in check 'ownd'"),
        ("checks: [{use: [owned], then: refuse}]\n", "entry 1: no built-in check"),
        ("checks: [{use: owned, then: warn}]\n", "entry 1: `then` must be one of refuse, raise medium-risk, raise high-risk, note, got 'warn'"),
        ("checks: [{use: owned, then: refuse}, {use: owned, then: note}]\n", "entry 2: 'owned' is listed twice"),
        ("checks: [{use: owned, then: raise low-risk}]\n", "entry 1: `then` must be one of"),
        ("checks: [{use: touches, then: note}]\n", "entry 1: touches needs `paths`"),
        ("checks: [{use: touches, paths: [], then: note}]\n", "entry 1: `paths` must be a list with at least one path"),
        ("checks: [{use: touches, paths: src/, then: note}]\n", "entry 1: `paths` must be a list"),
        ("checks: [{use: touches, paths: ['/'], then: note}]\n", "entry 1: `paths` holds '/', which is not a path"),
        ("checks: [{use: touches, paths: [./src], then: note}]\n", "entry 1: `paths` holds './src'; write it relative"),
        ("checks: [{use: touches, paths: [/etc], then: note}]\n", "entry 1: `paths` holds '/etc'; write it relative"),
        ("checks: [{run: '', then: note}]\n", "entry 1: `run` must be a command on one line"),
        ("checks: [{run: \"a\\nb\", then: note}]\n", "entry 1: `run` must be a command on one line"),
        ("checks: [{run: x, use: owned, then: note}]\n", "entry 1: must hold `use` or `run`"),
        ("checks: [{run: x, then: note}, {run: x, then: refuse}]\n", "entry 2: 'x' is listed twice"),
    ],
)
def test_a_list_with_a_mistake_stops_the_check(kept, text, problem):
    set_list(kept.repo, text)
    res = kept.run_check()
    assert res.returncode == 2
    assert f"check_report: {change_checks.LIST_RELATIVE}: {problem}" in res.stderr
    assert res.stdout == ""


# ---- the human's own commands ----

LOOK_FOR_BAD = """import json, sys
change = json.load(sys.stdin)
bad = [f for f in change["files"] if "bad" in open(f).read()]
print("\\n".join(f"{f} holds bad" for f in bad))
sys.exit(1 if bad else 0)
"""


def own(repo, command, then, script=None):
    if script is not None:
        write(os.path.join(repo, ".planning", "checks", "own.py"), script)
    set_list(repo, f"checks:\n  - run: {json.dumps(command)}\n    then: {then}\n")


def test_an_own_script_refuses_what_it_finds(kept):
    own(kept.repo, "python3 .planning/checks/own.py", "refuse", LOOK_FOR_BAD)
    res = kept.run_check()
    assert res.returncode == 0, res.stdout + res.stderr
    assert "ok python3 .planning/checks/own.py: nothing found\n" in res.stdout
    kept.on_branch(files=[("src/a.py", "bad = 1\n")])
    res = kept.assert_fail("python3 .planning/checks/own.py")
    assert ": src/a.py holds bad\n" in res.stdout


def test_an_own_script_learns_about_the_change_on_stdin(kept):
    out = os.path.join(kept.tmp, "seen.json")
    own(kept.repo, f"cat > {out}", "refuse")
    assert kept.run_check().returncode == 0
    with open(out, encoding="utf-8") as fh:
        seen = json.load(fh)
    rev = lambda name: git(kept.repo, "rev-parse", name).stdout.strip()
    assert seen == {
        "package": "T1", "repo": kept.repo, "base": rev("main"), "head": rev("pkg/T1"), "files": ["src/a.py"],
        "package_file": os.path.join(kept.repo, ".planning", "ledger", "T1.package.yaml"), "report": kept.report,
    }


def test_the_branch_cannot_replace_an_own_script(kept):
    own(kept.repo, "python3 .planning/checks/own.py", "refuse", LOOK_FOR_BAD)
    git(kept.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(kept.repo, "src", "a.py"), "bad = 1\n")
    write(os.path.join(kept.repo, ".planning", "checks", "own.py"), "")
    git(kept.repo, "add", "-f", "src", ".planning/checks")
    git(kept.repo, "commit", "-q", "-m", "loosen the script")
    git(kept.repo, "checkout", "-q", "main")
    write(os.path.join(kept.repo, ".planning", "checks", "own.py"), LOOK_FOR_BAD)
    sha = git(kept.repo, "rev-parse", "pkg/T1").stdout.strip()
    kept.write_report(GOOD_REPORT.format(sha=sha), sha=sha)
    kept.assert_fail("python3 .planning/checks/own.py")


def test_an_own_command_cannot_change_the_code_it_looks_at(kept):
    own(kept.repo, "rm -rf src", "refuse")
    assert kept.run_check().returncode == 0
    assert git(kept.repo, "status", "--porcelain", "--", "src").stdout == ""


@pytest.mark.parametrize(
    "command, why",
    [
        ("no-such-program", "exits 127"),
        ("echo boom >&2; exit 3", "exits 3: boom"),
        ("python3 -c 'raise ValueError(7)'", "exits 1 and prints no finding: ValueError: 7"),
    ],
)
def test_an_own_command_without_an_answer_stops_unless_it_only_notes(kept, command, why):
    for then in ("refuse", "raise medium-risk"):
        own(kept.repo, command, then)
        res = kept.run_check()
        assert res.returncode == 2, res.stdout
        assert f"check_report: check '{command}' could not run: {why}" in res.stderr
        assert "raised" not in checks_record.load(kept.repo, "T1")
    own(kept.repo, command, "note")
    res = kept.run_check()
    assert res.returncode == 0
    assert f"note {command}: could not run: {why}" in res.stdout


def test_many_findings_are_cut_short(kept):
    own(kept.repo, "seq 1 25; exit 1", "refuse")
    assert "; 10; and 15 more\n" in kept.run_check().stdout


def test_missing_programs_are_found_without_running_anything(tmp_path):
    repo = str(tmp_path)
    write(os.path.join(repo, ".planning", "checks", "there.py"), "")
    listed = change_checks.parse(json.dumps({"checks": [
        {"run": "no-such-program --x", "then": "refuse"},
        {"run": "python3 .planning/checks/gone.py", "then": "raise high-risk"},
        {"run": "A=1 python3 .planning/checks/there.py", "then": "refuse"},
        {"run": "also-not-there", "then": "note"},
        {"run": "(cd src && ls)", "then": "refuse"},
    ]}))
    assert change_checks.missing_programs(listed, repo) == ["no-such-program --x", "python3 .planning/checks/gone.py"]


# ---- raising the route ----


def touching(*rules):
    return json.dumps({"checks": [{"use": "touches", "paths": paths, "then": then} for paths, then in rules]})


@pytest.mark.parametrize("path", ["src/", "src", "src/a.py", "src/*.py", "**.py"])
def test_a_change_under_a_listed_path_raises_the_route(kept, path):
    set_list(kept.repo, touching(([path], "raise medium-risk")))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout + res.stderr
    assert "raise medium-risk by touches: src/a.py\n" in res.stdout
    record = checks_record.load(kept.repo, "T1")
    assert record["raised"]["route"] == "medium-risk"
    assert record["raised"]["why"] == ["touches: src/a.py"]
    assert record["handoff"]["notes"] == ["touches: src/a.py"]


@pytest.mark.parametrize("path", ["sr", "a.py", "other/", "src/a.pyc"])
def test_other_paths_do_not_raise(kept, path):
    set_list(kept.repo, touching(([path], "raise medium-risk")))
    res = kept.run_check()
    assert "ok touches: none of these paths changed\n" in res.stdout
    assert "raised" not in checks_record.load(kept.repo, "T1")


def test_a_deleted_file_counts_as_touched(kept):
    kept.on_branch(delete=["tests/test_a.py"])
    set_list(kept.repo, touching((["tests/"], "raise high-risk")))
    kept.run_check()
    assert checks_record.load(kept.repo, "T1")["raised"]["route"] == "high-risk"


def own_everything(kept, risk="LOW"):
    text = BASE_PKG.format(id="T1", report=kept.report).replace("src/a.py", '"**"')
    write_package(kept.repo, "T1", text=re.sub(r"risk: \w+", f"risk: {risk}", text))


def own_all_of_src(kept):
    kept.write_pkg(text=BASE_PKG.format(id="T1", report=kept.report).replace("src/a.py", "src/"))


def moved_out_of_auth(kept):
    """The package moves a file it does not own into src/, which it owns."""
    own_all_of_src(kept)
    write(os.path.join(kept.repo, "auth", "login.py"), "one = 1\ntwo = 2\nthree = 3\n")
    commit_all(kept.repo, "auth")
    git(kept.repo, "checkout", "-q", "pkg/T1")
    git(kept.repo, "merge", "-q", "--no-edit", "main")
    git(kept.repo, "checkout", "-q", "main")
    kept.on_branch(files=[("src/login.py", "one = 1\ntwo = 2\nthree = 3\n")], delete=["auth/login.py"])


def test_a_file_moved_out_of_a_folder_that_is_not_owned_is_refused(kept):
    moved_out_of_auth(kept)
    set_list(kept.repo, listing())
    assert "FAIL owned: outside contract: auth/login.py\n" in kept.run_check().stdout


def test_a_file_moved_out_of_a_listed_path_raises_the_route(kept):
    moved_out_of_auth(kept)
    set_list(kept.repo, touching((["auth/"], "raise high-risk")))
    kept.run_check()
    assert checks_record.load(kept.repo, "T1")["raised"]["why"] == ["touches: auth/login.py"]


@pytest.mark.parametrize("name", ["café.py", "a b.py", 'quo"te.py'])
def test_a_file_name_git_would_quote_is_checked_like_any_other(kept, name):
    own_all_of_src(kept)
    set_list(kept.repo, listing())
    kept.on_branch(files=[(f"src/{name}", "x = 1\n")])
    assert "ok owned:" in kept.run_check().stdout
    kept.on_branch(files=[(f"src/{name}", AWS_KEY), (f"src/tests/{name}", "def test_x():\n    self.skipTest('x')\n")])
    out = kept.run_check().stdout
    assert f"FAIL secrets: possible secret at src/{name}:1\n" in out
    assert "FAIL tests-kept:" in out and f"src/tests/{name}" in out


def test_the_highest_route_wins_in_any_order(kept):
    rules = [(["src/"], "raise medium-risk"), (["src/a.py"], "raise high-risk")]
    for order in (rules, rules[::-1]):
        set_list(kept.repo, touching(*order))
        kept.run_check()
        assert checks_record.load(kept.repo, "T1")["raised"]["route"] == "high-risk"
        os.remove(checks_record.path(kept.repo, "T1"))


# ---- low stays low only when the program changed in one file ----


@pytest.mark.parametrize(
    "extra, raised",
    [
        ([], False),
        (["tests/test_b.py", "docs/a.md", "NOTES.txt"], False),
        (["agent_tests/__init__.py", "agent_tests/helpers.py", "conftest.py"], False),
        (["src/b.py"], True),
        (["src/latests/b.py"], True),
        (["config.yaml"], True),
    ],
)
def test_a_low_risk_change_to_more_than_one_program_file_gets_a_reviewer(kept, extra, raised):
    own_everything(kept)
    kept.on_branch(files=[(path, "y = 2\n") for path in ["src/a.py", *extra]])
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    record = checks_record.load(kept.repo, "T1").get("raised")
    assert bool(record) == raised
    if raised:
        assert record["route"] == "medium-risk"
        assert record["why"] == [f"one-file: 2 program files changed: {', '.join(sorted(['src/a.py', *extra]))}"]


def test_a_change_that_gets_a_reviewer_anyway_may_span_files(kept):
    own_everything(kept, risk="MEDIUM")
    kept.on_branch(files=[("src/a.py", "x = 1\n"), ("src/b.py", "x = 1\n")])
    assert kept.run_check().returncode == 0
    assert "raised" not in checks_record.load(kept.repo, "T1")


def test_a_raise_stays_when_a_later_commit_has_no_finding(kept):
    set_list(kept.repo, touching((["src/"], "raise high-risk")))
    kept.run_check()
    set_list(kept.repo, touching((["src/"], "raise medium-risk")))
    kept.run_check()
    set_list(kept.repo, "checks: []\n")
    kept.run_check()
    assert checks_record.load(kept.repo, "T1")["raised"]["route"] == "high-risk"


def test_a_refused_change_raises_nothing_yet(kept):
    FAULTS["owned"](kept)
    set_list(kept.repo, listing() + "  - use: touches\n    paths: [src/]\n    then: raise medium-risk\n")
    res = kept.assert_fail("owned")
    assert "raise medium-risk by touches: src/a.py" in res.stdout
    assert checks_record.load(kept.repo, "T1") == {}


def test_this_repository_keeps_the_shipped_checks_and_names_its_sensitive_paths():
    root = os.path.join(HELPERS_DIR, "..", "..")
    listed = change_checks.load(root)
    assert [e for e in listed if e.name != "touches"] == change_checks.default_list()
    with open(os.path.join(root, change_checks.LIST_RELATIVE), encoding="utf-8") as fh:
        rules = [e for e in yaml.safe_load(fh)["checks"] if e.get("use") == "touches"]
    paths = [p for rule in rules for p in rule["paths"]]
    assert paths and all(os.path.exists(os.path.join(root, p)) for p in paths), paths
