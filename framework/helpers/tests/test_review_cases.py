import json
import os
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


def check(repo, outcome, *given, review="rev.md", pkg_id="T1"):
    result = {"kind": "review", "outcome": outcome, "cases": list(given)}
    return run_script("review_cases.py", repo, pkg_id, review, json.dumps(result))


def replace(repo, old, new, contract="a works", request=("add numbers,\nand print `2.0s`",)):
    """Package `new` corrects `old` and goes on from its commits, as orch_open leaves it."""
    git(repo, "branch", f"pkg/{new}", f"pkg/{old}")
    text = BASE_PKG.format(id=new, report=f"{new}.md").replace("risk: LOW", "risk: MEDIUM").replace("a works", contract)
    write_package(repo, new, text=f"{text}replaces: {old}\n")
    write(os.path.join(repo, ".planning", "ledger", f"{new}.request.json"), json.dumps(list(request)))
    write(os.path.join(repo, f"{new}-rev.md"), "fine\n")
    cases(repo, f"{new}-rev.md")


def record(repo, outcome, *given, review="rev.md", pkg_id="T1"):
    write(os.path.join(repo, f"{review}.result.json"), json.dumps({"kind": "review", "outcome": outcome, "cases": list(given)}))
    return run_script("record_review.py", repo, pkg_id, review)


def refused(res, *words):
    assert res.returncode == 1, res.stdout + res.stderr
    for word in words:
        assert word in res.stdout + res.stderr


def test_ok_needs_a_case_for_every_claim(repo):
    refused(check(repo, "pass"), "C1 has no case")
    assert check(repo, "pass", ADD_WORKS).returncode == 0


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


def test_the_record_is_made_only_when_the_cases_agree_with_the_verdict(repo):
    refused(record(repo, "pass", ADD_WORKS, PRINTS), "nothing recorded")
    assert checks_record.load(repo, "T1") == {}
    assert record(repo, "fail", ADD_WORKS, PRINTS).returncode == 0
    assert checks_record.load(repo, "T1")["review"]["result"] == "FAIL"


def test_after_a_fail_the_same_case_must_pass_even_if_the_next_reviewer_leaves_it_out(repo):
    assert record(repo, "fail", PRINTS).returncode == 0
    write(os.path.join(repo, "rev2.md"), "fine\n")
    cases(repo, "rev2.md")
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
