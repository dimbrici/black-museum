import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

sys.path.insert(0, HELPERS_DIR)
import checks_record

GAP = {"plan": "missing", "case": "refund() twice", "leads_to": "money goes out twice", "quote": "refuse a second refund"}


@pytest.fixture
def repo(tmp_path):
    repo = make_repo(str(tmp_path))
    write_package(repo, "T1", text=BASE_PKG.format(id="T1", report="r.md"))
    return repo


def record(repo, result=None):
    if result is not None:
        write(os.path.join(repo, "g.md.result.json"), json.dumps({"kind": "goldfish", **result}))
    res = run_script("record_goldfish.py", repo, "T1", "g.md")
    assert res.returncode == 0, res.stderr
    return res.stdout.strip()


def test_findings_are_printed_recorded_and_listed_with_those_of_the_reviews(repo):
    said = record(repo, {"outcome": "done", "findings": [GAP]})
    assert "refund() twice" in said and "money goes out twice" in said
    assert checks_record.load(repo, "T1")["goldfish"] == {"answered": True, "findings": [GAP]}
    listed = run_script("plan_findings.py", repo).stdout
    assert "1 plan read by the goldfish, 1 finding" in listed
    assert "## Missing from the plan (1)\n- T1, before the code: refund() twice" in listed


@pytest.mark.parametrize("result", [
    None,
    {"outcome": "timeout"},
    {"outcome": "no_report", "reason": "stopped"},
    {"outcome": "done", "findings": []},
    {"outcome": "done"},
])
def test_a_goldfish_without_findings_never_stops_the_package(repo, result):
    assert record(repo, result) == ""
    answered = result is not None and result["outcome"] == "done"
    assert checks_record.load(repo, "T1")["goldfish"] == {"answered": answered, "findings": []}


def status(repo, pkg_id):
    return json.loads(run_script("merge_package.py", repo, pkg_id, "--status").stdout)


def test_a_package_that_corrects_the_plan_is_not_read_again(repo):
    assert status(repo, "T1")["plan_read"] is False
    record(repo)
    for new, old in (("T2", "T1"), ("T3", "T2")):
        write_package(repo, new, text=BASE_PKG.format(id=new, report=f"{new}.md") + f"replaces: {old}\n")
        assert status(repo, new)["plan_read"] is True
