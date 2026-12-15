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


def review(repo, text):
    write(os.path.join(repo, "rev.md"), text)
    return run_script("record_review.py", repo, "T1", "rev.md")


def test_pass_is_recorded_at_the_branch_head(repo):
    res = review(repo, "all rows ok\nOK\nREVIEW_COMPLETE: T1 RESULT=PASS REPORT=rev.md\n")
    assert res.returncode == 0, res.stderr
    head = checks_record.branch_head(repo, "pkg/T1")
    assert checks_record.current(repo, "T1", "review", head) == {"commit": head, "result": "PASS"}


def test_fail_is_recorded_as_fail(repo):
    assert review(repo, "finding\nREVIEW_COMPLETE: T1 RESULT=FAIL REPORT=rev.md\n").returncode == 0
    assert checks_record.load(repo, "T1")["review"]["result"] == "FAIL"


@pytest.mark.parametrize("text", [
    "no marker here\n",
    "REVIEW_INSUFFICIENT: T1 REQUIRED_CAPABILITY=x REASON=y REPORT=rev.md\n",
    "REVIEW_COMPLETE: T2 RESULT=PASS REPORT=rev.md\n",
    "REVIEW_COMPLETE: T1 RESULT=PASS REPORT=rev.md\nmore text after it\n",
])
def test_nothing_is_recorded_without_a_marker_for_this_package(repo, text):
    res = review(repo, text)
    assert res.returncode == 1
    assert checks_record.load(repo, "T1") == {}


def test_missing_review_file_is_an_error(repo):
    assert run_script("record_review.py", repo, "T1", "nope.md").returncode == 2
