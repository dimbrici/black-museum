import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import (
    BASE_PKG,
    HELPERS_DIR,
    commit_all,
    git,
    make_repo,
    run_script,
    write,
    write_package,
)

sys.path.insert(0, HELPERS_DIR)
import checks_record

ADD_WORKS = {"claim": "C1", "quote": "a works", "run": "python3 review_cases/adds.py"}
PRINTS = {"claim": "C1", "quote": "print `2.0s`", "run": "python3 review_cases/prints.py"}


@pytest.fixture
def repo(tmp_path):
    """T1 on its branch: src/a.py adds, but prints a space the human did not ask for."""
    repo = make_repo(str(tmp_path))
    git(repo, "checkout", "-q", "-b", "pkg/T1")
    write(os.path.join(repo, "src", "a.py"), "def add(a, b):\n    return a + b\n\nwait = '2.0 s'\n")
    commit_all(repo)
    git(repo, "checkout", "-q", "main")
    write_package(repo, "T1", text=BASE_PKG.format(id="T1", report="r.md").replace("risk: LOW", "risk: MEDIUM"))
    write(os.path.join(repo, ".planning", "ledger", "T1.request.json"), json.dumps(["add numbers,\nand print `2.0s`"]))
    write(os.path.join(repo, "rev.md"), "looked at it\n")
    cases(repo, "rev.md")
    return repo


def cases(repo, review):
    folder = os.path.join(repo, f"{review}.cases")
    write(os.path.join(folder, "adds.py"), "import sys; sys.path.insert(0, 'src')\nimport a\nassert a.add(1, 2) == 3\n")
    write(os.path.join(folder, "prints.py"), "import sys; sys.path.insert(0, 'src')\nimport a\nassert a.wait == '2.0s', a.wait\n")


def fix(repo):
    git(repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(repo, "src", "a.py"), "def add(a, b):\n    return a + b\n\nwait = '2.0s'\n")
    git(repo, "commit", "-qam", "fix")
    git(repo, "checkout", "-q", "main")


def run_with_timeout(name, *args, env=None, timeout=60):
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run(
        [sys.executable, os.path.join(HELPERS_DIR, name), *args],
        capture_output=True, text=True, check=False, env=full, timeout=timeout,
    )


def check(repo, outcome, *given, review="rev.md", pkg_id="T1", env=None, timeout=60):
    result = {"kind": "review", "outcome": outcome, "cases": list(given)}
    return run_with_timeout("review_cases.py", repo, pkg_id, review, json.dumps(result), env=env, timeout=timeout)


def replace(repo, old, new, contract="a works", request=("add numbers,\nand print `2.0s`",)):
    """Package `new` corrects `old` and goes on from its commits, as orch_open leaves it."""
    git(repo, "branch", f"pkg/{new}", f"pkg/{old}")
    text = BASE_PKG.format(id=new, report=f"{new}.md").replace("risk: LOW", "risk: MEDIUM").replace("a works", contract)
    write_package(repo, new, text=f"{text}replaces: {old}\n")
    write(os.path.join(repo, ".planning", "ledger", f"{new}.request.json"), json.dumps(list(request)))
    write(os.path.join(repo, f"{new}-rev.md"), "fine\n")
    cases(repo, f"{new}-rev.md")


def record(repo, outcome, *given, review="rev.md", pkg_id="T1", env=None, timeout=60):
    write(os.path.join(repo, f"{review}.result.json"), json.dumps({"kind": "review", "outcome": outcome, "cases": list(given)}))
    return run_with_timeout("record_review.py", repo, pkg_id, review, env=env, timeout=timeout)


def refused(res, *words):
    assert res.returncode == 1, res.stdout + res.stderr
    for word in words:
        assert word in res.stdout + res.stderr



def set_contract(repo, ids, risk="HIGH"):
    rows = "\n".join(
        f'  - {{id: {row_id}, claim: "a works", evidence: "make test"}}' for row_id in ids
    )
    text = BASE_PKG.format(id="T1", report="r.md")
    text = text.replace("risk: LOW", f"risk: {risk}")
    start = text.index("contract:\n")
    end = text.index("checks:", start)
    write_package(repo, "T1", text=text[:start] + f"contract:\n{rows}\n" + text[end:])

def test_a_medium_ok_needs_no_cases(repo):
    assert check(repo, "pass").returncode == 0


def test_eleven_cases_are_refused(repo):
    refused(check(repo, "pass", *([ADD_WORKS] * 11)), "at most 10")


def test_a_high_risk_ok_with_twelve_rows_needs_ten_covered(repo):
    ids = [f"C{n}" for n in range(1, 13)]
    set_contract(repo, ids)
    assert check(repo, "pass", *[{**ADD_WORKS, "claim": i} for i in ids[:10]]).returncode == 0
    refused(check(repo, "pass", *[{**ADD_WORKS, "claim": i} for i in ids[:9]]), "at least 10")


def test_a_high_risk_ok_with_three_rows_needs_all_three(repo):
    ids = ["C1", "C2", "C3"]
    set_contract(repo, ids)
    refused(check(repo, "pass", *[{**ADD_WORKS, "claim": i} for i in ids[:2]]), "C3 has no case")
    assert check(repo, "pass", *[{**ADD_WORKS, "claim": i} for i in ids]).returncode == 0

def test_ok_is_refused_while_a_case_fails_and_the_output_is_shown(repo):
    refused(check(repo, "pass", ADD_WORKS, PRINTS), "case 2", "prints.py", "AssertionError: 2.0 s")


def test_a_fail_needs_a_failing_case(repo):
    refused(check(repo, "fail", ADD_WORKS), "no case fails")
    refused(check(repo, "fail"), "no case fails")
    assert check(repo, "fail", PRINTS).returncode == 0


@pytest.mark.parametrize("quote", ["it must be fast", "", None])
def test_a_quote_must_be_in_the_request_the_contract_or_the_spec(repo, quote):
    refused(check(repo, "fail", {**PRINTS, "quote": quote}), "case 1", "quote")


@pytest.mark.parametrize("quote", ["add numbers, and print", "> add numbers,\n> and print", "a works", "do the thing"])
def test_line_breaks_do_not_matter_in_a_quote(repo, quote):
    assert check(repo, "pass", {**ADD_WORKS, "quote": quote}).returncode == 0


def test_a_quote_from_a_cited_spec_section_counts_and_from_another_one_does_not(repo):
    write(os.path.join(repo, ".planning", "specs", "s.md"), "# Spec\n\n## Feature A\n\nadds two numbers\n\n## Feature B\n\nis green\n")
    assert check(repo, "pass", {**ADD_WORKS, "quote": "adds two numbers"}).returncode == 0
    refused(check(repo, "pass", {**ADD_WORKS, "quote": "is green"}), "quote")


def test_what_cannot_be_tested_needs_a_reason_and_a_line_that_is_there(repo):
    read = {"claim": "C1", "quote": "a works", "not_tested": "needs a printer", "at": "src/a.py:2"}
    assert check(repo, "pass", read).returncode == 0
    for wrong in ({"at": "src/a.py:99"}, {"at": "src/none.py:1"}, {"at": "src/a.py"}, {"at": None}, {"not_tested": " "}):
        refused(check(repo, "pass", {**read, **wrong}), "case 1")


@pytest.mark.parametrize("case, words", [
    ({**ADD_WORKS, "claim": "C9"}, "C9"),
    ({**ADD_WORKS, "run": "no-such-tool"}, "cannot run"),
    ({**ADD_WORKS, "not_tested": "why", "at": "src/a.py:1"}, "either run or not_tested"),
    ({"claim": "C1", "quote": "a works"}, "either run or not_tested"),
    ("a string", "case 1"),
])
def test_a_case_that_says_nothing_is_refused(repo, case, words):
    refused(check(repo, "pass", case), words)


def test_cases_run_in_a_clean_copy_of_the_branch(repo):
    write(os.path.join(repo, "left-over"), "x")
    res = check(repo, "pass", {**ADD_WORKS, "run": "test ! -e left-over && test -f src/a.py && touch residue"})
    assert res.returncode == 0, res.stdout
    assert not os.path.exists(os.path.join(repo, "residue"))


RECURSES = """import os
import subprocess
import sys


def test_root_pytest_collects_this():
    depth = int(os.environ.get("REVIEW_DEPTH", "0")) + 1
    if depth >= 3:
        raise AssertionError(f"review_cases recursed to depth {depth}")
    env = dict(os.environ, REVIEW_DEPTH=str(depth))
    res = subprocess.run([sys.executable, "-m", "pytest", "-q"], env=env, check=False)
    assert res.returncode == 0, f"nested pytest failed at depth {depth}"
"""


def test_a_case_that_runs_pytest_with_no_path_ends_and_collects_nothing_from_review_cases(repo):
    write(os.path.join(repo, "rev.md.cases", "test_recurses.py"), RECURSES)
    res = check(repo, "pass", {**ADD_WORKS, "run": "python3 -m pytest -q"}, env={"PYTEST_ADDOPTS": ""}, timeout=30)
    assert res.returncode == 1
    assert "no tests ran" in res.stdout
    assert "recursed to depth" not in res.stdout


def test_a_case_of_an_earlier_review_that_runs_pytest_with_no_path_also_ends(repo):
    write(os.path.join(repo, "rev.md.cases", "test_recurses.py"), RECURSES)
    recursive = {**ADD_WORKS, "run": "python3 -m pytest -q"}
    assert record(repo, "fail", recursive, env={"PYTEST_ADDOPTS": ""}, timeout=30).returncode == 0
    write(os.path.join(repo, "rev2.md"), "fine\n")
    cases(repo, "rev2.md")
    res = check(repo, "pass", ADD_WORKS, review="rev2.md", env={"PYTEST_ADDOPTS": ""}, timeout=30)
    assert res.returncode == 1
    assert "earlier review" in res.stdout
    assert "no tests ran" in res.stdout
    assert "recursed to depth" not in res.stdout


@pytest.mark.parametrize("target", [
    "review_cases/test_target.py",
    "review_cases/test_target.py::test_one",
    "review_cases",
    "review_cases/",
])
def test_a_path_named_on_the_pytest_command_line_still_runs(repo, target):
    write(os.path.join(repo, "rev.md.cases", "test_target.py"), "def test_one():\n    pass\n")
    case = {**ADD_WORKS, "run": f"python3 -m pytest -q {target}"}
    res = check(repo, "pass", case, env={"PYTEST_ADDOPTS": ""}, timeout=30)
    assert res.returncode == 0, res.stdout


def test_options_already_in_pytest_addopts_still_apply(repo):
    write(
        os.path.join(repo, "rev.md.cases", "test_two.py"),
        "def test_green():\n    pass\n\n\ndef test_red():\n    assert False\n",
    )
    case = {**ADD_WORKS, "run": "python3 -m pytest -q review_cases/test_two.py"}
    res = check(repo, "pass", case, env={"PYTEST_ADDOPTS": "-k green"}, timeout=30)
    assert res.returncode == 0, res.stdout


def test_the_record_is_made_only_when_the_cases_agree_with_the_verdict(repo):
    refused(record(repo, "pass", ADD_WORKS, PRINTS), "nothing recorded")
    assert checks_record.load(repo, "T1") == {}
    assert record(repo, "fail", ADD_WORKS, PRINTS).returncode == 0
    assert checks_record.load(repo, "T1")["review"]["result"] == "FAIL"


def test_after_a_fail_the_same_case_must_pass_even_if_the_next_reviewer_leaves_it_out(repo):
    assert record(repo, "fail", PRINTS).returncode == 0
    write(os.path.join(repo, "rev2.md"), "fine\n")
    cases(repo, "rev2.md")
    refused(check(repo, "pass", review="rev2.md"), "earlier review", "prints.py")
    refused(check(repo, "pass", ADD_WORKS, review="rev2.md"), "earlier review", "prints.py")
    assert check(repo, "fail", ADD_WORKS, review="rev2.md").returncode == 0, "the earlier case is failing case enough"
    fix(repo)
    assert record(repo, "pass", ADD_WORKS, review="rev2.md").returncode == 0
    assert checks_record.load(repo, "T1")["review"]["result"] == "PASS"
    git(repo, "checkout", "-q", "pkg/T1")
    git(repo, "revert", "--no-edit", "HEAD")
    git(repo, "checkout", "-q", "main")
    refused(check(repo, "pass", ADD_WORKS, review="rev2.md"), "earlier review")


def test_a_replacement_still_has_to_pass_the_cases_that_failed_before(repo):
    assert record(repo, "fail", PRINTS).returncode == 0
    replace(repo, "T1", "T2")
    replace(repo, "T2", "T3")
    t3 = {"review": "T3-rev.md", "pkg_id": "T3"}
    refused(record(repo, "pass", ADD_WORKS, **t3), "earlier review", "prints.py")
    assert record(repo, "fail", ADD_WORKS, **t3).returncode == 0
    replace(repo, "T3", "T4")
    refused(check(repo, "pass", ADD_WORKS, review="T4-rev.md", pkg_id="T4"), "earlier review", "prints.py")
    git(repo, "checkout", "-q", "pkg/T4")
    write(os.path.join(repo, "src", "a.py"), "def add(a, b):\n    return a + b\n\nwait = '2.0s'\n")
    git(repo, "commit", "-qam", "fix")
    git(repo, "checkout", "-q", "main")
    assert check(repo, "pass", ADD_WORKS, review="T4-rev.md", pkg_id="T4").returncode == 0


def test_a_replacement_that_corrects_the_contract_drops_the_cases_of_the_old_words(repo):
    broken = {"claim": "C1", "quote": "a works", "run": "false"}
    assert record(repo, "fail", broken).returncode == 0
    replace(repo, "T1", "T2", contract="a adds")
    works = {**ADD_WORKS, "quote": "a adds"}
    assert check(repo, "pass", works, review="T2-rev.md", pkg_id="T2").returncode == 0


def test_usage_and_package_errors(repo):
    assert run_script("review_cases.py", repo).returncode == 2
    assert run_script("review_cases.py", repo, "T9", "rev.md", "{}").returncode == 2
    assert run_script("review_cases.py", repo, "T1", "rev.md", "{").returncode == 2


RULE_SPEC = (
    "## R1: The output stays clean\n"
    "The printed value is exactly two point oh.\n\n"
    "### Notes\n"
    "Keep the text tidy.\n\n"
    "## R2: Names say what they mean\n"
    "Every name reads as plain English.\n"
)

RULE_QUOTE = "The printed value is exactly two point oh"
RULE_AT = "src/a.py:4"
RULE_PASS = {
    "claim": "R1",
    "quote": RULE_QUOTE,
    "run": "python3 review_cases/adds.py",
    "at": "src/a.py:2",
}
RULE_FAIL = {
    "claim": "R1",
    "quote": RULE_QUOTE,
    "run": "python3 review_cases/prints.py",
    "at": RULE_AT,
}


def write_spec(repo, text=RULE_SPEC):
    write(os.path.join(repo, "docs", "SPEC.md"), text)


def test_a_rule_case_passes_with_run_or_not_tested_and_names_a_line(repo):
    write_spec(repo)
    assert check(repo, "pass", ADD_WORKS, RULE_PASS).returncode == 0
    not_tested = {
        "claim": "R1",
        "quote": "Keep the text tidy",
        "not_tested": "needs a printer",
        "at": RULE_AT,
    }
    assert check(repo, "pass", ADD_WORKS, not_tested).returncode == 0


def test_a_rule_case_quote_must_be_in_that_rules_section(repo):
    write_spec(repo)
    refused(
        check(repo, "pass", ADD_WORKS, {**RULE_PASS, "quote": "a works"}),
        "quote",
        "R1",
    )
    refused(
        check(repo, "pass", ADD_WORKS, {**RULE_PASS, "quote": "Every name reads as plain English"}),
        "quote",
        "R1",
    )


def test_a_rule_case_needs_the_path_line_that_breaks_it_with_run_and_not_tested(repo):
    write_spec(repo)
    for at in (None, "src/a.py:99", "src/none.py:1", "src/a.py"):
        missing = {k: v for k, v in RULE_PASS.items() if k != "at"}
        if at is not None:
            missing["at"] = at
        refused(check(repo, "pass", ADD_WORKS, missing), "path:line", "breaks it")
        not_tested = {
            "claim": "R1",
            "quote": RULE_QUOTE,
            "not_tested": "needs a printer",
        }
        if at is not None:
            not_tested["at"] = at
        refused(check(repo, "pass", ADD_WORKS, not_tested), "path:line", "breaks it")
    assert check(repo, "pass", ADD_WORKS, RULE_PASS).returncode == 0


def test_a_contract_case_cannot_quote_a_rule_and_is_told_which_rule_id_to_use(repo):
    write_spec(repo)
    refused(
        check(repo, "pass", ADD_WORKS, {"claim": "C1", "quote": RULE_QUOTE, "run": "python3 review_cases/adds.py"}),
        "quote",
        "use R1 as the claim",
    )


def test_a_contract_row_with_a_rule_id_is_meant_as_the_contract_row(repo):
    write_spec(repo)
    text = BASE_PKG.format(id="T1", report="r.md").replace("risk: LOW", "risk: MEDIUM")
    write_package(repo, "T1", text=text.replace("C1", "R1"))
    assert check(repo, "pass", {"claim": "R1", "quote": "a works", "run": "python3 review_cases/adds.py"}).returncode == 0


def test_a_failing_rule_case_is_recorded_and_bears_out_a_fail(repo):
    write_spec(repo)
    assert record(repo, "fail", RULE_FAIL).returncode == 0
    assert checks_record.load(repo, "T1")["review"]["failed"][0]["claim"] == "R1"
    failed = checks_record.load(repo, "T1")["review"]["failed"][0]
    assert failed["quote"] == RULE_QUOTE
    assert failed["at"] == RULE_AT
    refused(check(repo, "pass", ADD_WORKS), "earlier review", "R1", "prints.py")
    assert check(repo, "fail", ADD_WORKS).returncode == 0


def test_an_earlier_rule_case_runs_again_in_a_replacement_while_the_rule_holds_the_words(repo):
    write_spec(repo)
    assert record(repo, "fail", RULE_FAIL).returncode == 0
    replace(repo, "T1", "T2")
    t2 = {"review": "T2-rev.md", "pkg_id": "T2"}
    refused(record(repo, "pass", ADD_WORKS, **t2), "earlier review", "R1", RULE_AT)


def test_a_replacement_drops_a_rule_case_when_the_rule_no_longer_holds_the_words(repo):
    write_spec(repo)
    assert record(repo, "fail", RULE_FAIL).returncode == 0
    replace(repo, "T1", "T2")
    write_spec(
        repo,
        "## R1: The output stays clean\n"
        "The output is quiet now.\n",
    )
    assert check(repo, "pass", ADD_WORKS, review="T2-rev.md", pkg_id="T2").returncode == 0


def test_a_package_cannot_drop_a_failed_rule_case_by_changing_the_rule_itself(repo):
    write_spec(repo)
    text = BASE_PKG.format(id="T1", report="r.md").replace("risk: LOW", "risk: MEDIUM")
    write_package(repo, "T1", text=text.replace("[src/a.py", "[docs/SPEC.md, src/a.py"))
    assert record(repo, "fail", RULE_FAIL).returncode == 0
    git(repo, "checkout", "-q", "pkg/T1")
    write_spec(repo, "## R1: The output stays clean\nThe output is quiet now.\n")
    git(repo, "add", "docs/SPEC.md")
    git(repo, "commit", "-qm", "change the rule")
    git(repo, "checkout", "-q", "main")
    write(os.path.join(repo, "rev2.md"), "fine\n")
    cases(repo, "rev2.md")
    refused(check(repo, "pass", ADD_WORKS, review="rev2.md"), "earlier review", "R1")


def test_a_pass_needs_no_case_for_any_rule(repo):
    write_spec(repo)
    assert check(repo, "pass", ADD_WORKS).returncode == 0


def test_a_failing_cases_line_names_its_at_when_it_has_one(repo):
    write_spec(repo)
    refused(
        check(repo, "pass", ADD_WORKS, RULE_FAIL),
        "case 2 (R1, at src/a.py:4)",
        "prints.py",
    )
    refused(
        check(repo, "pass", ADD_WORKS, {**PRINTS, "at": "src/a.py:4"}),
        "case 2 (C1, at src/a.py:4)",
        "prints.py",
    )
