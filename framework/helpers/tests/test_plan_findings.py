import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write_package

sys.path.insert(0, HELPERS_DIR)
import checks_record


@pytest.fixture
def repo(tmp_path):
    repo = make_repo(str(tmp_path))
    for pkg_id in ("T1", "T2"):
        write_package(repo, pkg_id, text=BASE_PKG.format(id=pkg_id, report=f"{pkg_id}.md"))
    return repo


def bug(quote, plan=None, claim="request", folder="/r/rev.md.cases"):
    return {"claim": claim, "quote": quote, "run": "false", "folder": folder, **({"plan": plan} if plan else {})}


def reviewed(repo, pkg_id, *failed, result="FAIL"):
    checks_record.record(repo, pkg_id, "review", commit="c", result=result, failed=list(failed))


def shown(repo):
    res = run_script("plan_findings.py", repo)
    assert res.returncode == 0, res.stderr
    return res.stdout


def test_bugs_of_every_package_are_grouped_by_what_the_plan_did(repo):
    reviewed(repo, "T1", bug("refuse a second refund", "missing"), bug("round to cents", "wrong", "C1"))
    reviewed(repo, "T2", bug("keep the order", "right", "C1"), result="PASS")
    text = shown(repo)
    assert "2 packages reviewed, 3 bugs proved" in text
    missing, rest = text.split("## Wrong in the plan (1)")
    wrong, right = rest.split("## Right in the plan, missed by the coder (1)")
    assert "## Missing from the plan (1)" in missing and "- T1: refuse a second refund" in missing
    assert "- T1: round to cents" in wrong and "plan: C1: a works" in wrong
    assert "- T2: keep the order" in right


@pytest.mark.parametrize("plan", [None, "dunno", ["missing"]])
def test_a_bug_without_a_usable_label_is_still_listed(repo, plan):
    reviewed(repo, "T1", bug("refuse a second refund", plan))
    assert "## The reviewer did not say (1)\n- T1: refuse a second refund" in shown(repo)


def test_a_bug_taken_over_by_the_package_that_replaces_this_one_counts_once(repo):
    same = bug("refuse a second refund", "missing")
    reviewed(repo, "T1", same)
    reviewed(repo, "T2", same)
    assert "2 packages reviewed, 1 bug proved" in shown(repo)


def test_a_bug_the_next_review_writes_again_counts_once(repo):
    first = bug("refuse a second refund", "missing", folder="/r/rev-1.md.cases")
    again = bug("refuse a second refund", "missing", folder="/r/rev-2.md.cases")
    reviewed(repo, "T1", first, again)
    assert "1 bug proved" in shown(repo)


def replacing(repo, new, old, claim_of_new="a works"):
    text = BASE_PKG.format(id=new, report=f"{new}.md").replace("a works", claim_of_new) + f"replaces: {old}\n"
    write_package(repo, new, text=text)


def test_an_inherited_bug_the_new_review_writes_again_counts_once(repo):
    replacing(repo, "T2", "T1")
    old = bug("refuse a second refund", "missing", folder="/r/T1.md.cases")
    reviewed(repo, "T1", old)
    reviewed(repo, "T2", old, bug("refuse a second refund", "missing", folder="/r/T2.md.cases"))
    assert "1 bug proved" in shown(repo)


def test_a_label_given_only_by_a_later_review_is_kept(repo):
    first = bug("refuse a second refund", folder="/r/rev-1.md.cases")
    again = bug("refuse a second refund", "missing", folder="/r/rev-2.md.cases")
    reviewed(repo, "T1", first, again)
    assert "## Missing from the plan (1)\n- T1: refuse a second refund" in shown(repo)


def test_a_bug_belongs_to_the_package_that_had_it_first_whatever_the_names_sort_like(repo):
    write_package(repo, "T9", text=BASE_PKG.format(id="T9", report="T9.md"))
    replacing(repo, "T10", "T9", claim_of_new="a works twice")
    old = bug("refuse a second refund", "wrong", "C1")
    reviewed(repo, "T9", old)
    reviewed(repo, "T10", old)
    text = shown(repo)
    assert "- T9: refuse a second refund\n  plan: C1: a works\n" in text + "\n"
    assert "T10:" not in text


def test_a_quote_wrapped_differently_is_the_same_bug(repo):
    reviewed(repo, "T1", bug("refuse a second refund", folder="/r/1"), bug("refuse a\n> second refund", folder="/r/2"))
    assert "1 bug proved" in shown(repo)


def test_a_contract_row_over_several_lines_stays_on_one(repo):
    text = BASE_PKG.format(id="T1", report="T1.md").replace("a works", "a works\\n## not a heading")
    write_package(repo, "T1", text=text)
    reviewed(repo, "T1", bug("refuse a second refund", "wrong", "C1"))
    assert "plan: C1: a works ## not a heading" in shown(repo)


def test_nothing_recorded_yet(repo):
    checks_record.record(repo, "T1", "handoff", commit="c", notes=[])
    assert "0 packages reviewed, 0 bugs proved" in shown(repo)


def test_an_unreadable_record_is_named_not_skipped_in_silence(repo):
    with open(checks_record.path(repo, "T1"), "w", encoding="utf-8") as fh:
        fh.write("{")
    res = run_script("plan_findings.py", repo)
    assert res.returncode == 0
    assert "T1.checks.json" in res.stderr


def test_usage():
    assert run_script("plan_findings.py").returncode == 2
