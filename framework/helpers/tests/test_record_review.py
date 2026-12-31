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


@pytest.fixture
def repo(tmp_path):
    repo = make_repo(str(tmp_path))
    git(repo, "checkout", "-q", "-b", "pkg/T1")
    write(os.path.join(repo, "src", "a.py"), "x = 1\n")
    commit_all(repo)
    git(repo, "checkout", "-q", "main")
    write_package(repo, "T1", text=BASE_PKG.format(id="T1", report="r.md"))
    return repo


def case(command):
    return {"claim": "C1", "quote": "a works", "run": command}


def review(repo, text, result=None):
    review_path = os.path.join(repo, "rev.md")
    write(review_path, text)
    result_path = review_path + ".result.json"
    if result is None:
        if os.path.exists(result_path):
            os.remove(result_path)
    elif isinstance(result, str):
        write(result_path, result)
    else:
        write(result_path, json.dumps(result) + "\n")
    return run_script("record_review.py", repo, "T1", "rev.md")


def test_pass_is_recorded_at_the_branch_head(repo):
    res = review(repo, "all rows ok\nOK\n", {"kind": "review", "outcome": "pass", "summary": "ok", "cases": [case("true")]})
    assert res.returncode == 0, res.stderr
    head = checks_record.branch_head(repo, "pkg/T1")
    assert checks_record.current(repo, "T1", "review", head) == {"commit": head, "result": "PASS", "failed": []}


def test_fail_is_recorded_as_fail(repo):
    res = review(repo, "finding\n", {"kind": "review", "outcome": "fail", "summary": "1 finding", "cases": [case("false")]})
    assert res.returncode == 0, res.stderr
    assert checks_record.load(repo, "T1")["review"]["result"] == "FAIL"


@pytest.mark.parametrize("label", [{"plan": "missing"}, {"plan": "wrong"}, {"plan": "right"}, {}, {"plan": 7}])
def test_what_the_plan_said_is_kept_and_never_stops_a_verdict(repo, label):
    res = review(repo, "finding\n", {"kind": "review", "outcome": "fail", "summary": "", "cases": [{**case("false"), **label}]})
    assert res.returncode == 0, res.stderr
    [failed] = checks_record.load(repo, "T1")["review"]["failed"]
    assert failed.get("plan") == label.get("plan")


@pytest.mark.parametrize("result", [
    None,
    "{not json",
    {"kind": "review", "outcome": "insufficient", "reason": "no tool", "summary": ""},
    {"kind": "review", "outcome": "question", "reason": "clarify?", "summary": ""},
    {"kind": "review", "outcome": "no_report", "reason": "stopped", "summary": ""},
    {"kind": "readback", "outcome": "match", "summary": ""},
    {"kind": "implementation", "outcome": "ready", "summary": ""},
])
def test_nothing_is_recorded_without_a_review_verdict(repo, result):
    res = review(repo, "all rows ok\n", result)
    assert res.returncode == 1
    assert checks_record.load(repo, "T1") == {}


def test_missing_review_file_is_an_error(repo):
    assert run_script("record_review.py", repo, "T1", "nope.md").returncode == 2


def test_empty_review_file_records_nothing(repo):
    res = review(repo, "   \n", {"kind": "review", "outcome": "pass", "summary": "ok"})
    assert res.returncode == 1
    assert checks_record.load(repo, "T1") == {}
