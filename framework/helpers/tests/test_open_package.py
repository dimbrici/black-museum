"""open_package.py and own_work.py: the edges. The whole way from opening to merge, with planted
faults, is in pi-extensions/test/own-work.test.mjs."""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import (
    BASE_PKG,
    HELPERS_DIR,
    git,
    make_repo,
    run_script,
    write,
    write_package,
)

sys.path.insert(0, HELPERS_DIR)
import open_package
import own_work
import package_file

REQUEST = {
    "objective": "do: the 'thing' #1",
    "risk": "LOW",
    "owned_paths": ["src/a.py"],
    "contract": [{"claim": "a works", "evidence": "make test"}],
    "checks": ["true"],
    "specs_none": "none",
}


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


def merged(repo, pkg_id, check, when):
    write_package(repo, pkg_id, text=BASE_PKG.format(id=pkg_id, report="r.md").replace('["true"]', f'["{check}"]'))
    ledger = os.path.join(repo, ".planning", "ledger", f"{pkg_id}.md")
    write(ledger, "# x\n\n## INTEGRATED\n\nscope: a\n")
    os.utime(ledger, (when, when))


def test_what_is_written_loads_again_whatever_the_text_holds(repo):
    open_package.open_package(repo, REQUEST)
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert pkg["objective"] == REQUEST["objective"]
    assert (pkg["base"], pkg["branch"]) == ("main", "pkg/T1")


def test_given_claim_ids_stay_and_the_others_fill_the_gaps():
    rows = [{"claim": "a"}, {"id": "C1", "claim": "b"}, {"claim": "c"}]
    assert [r["id"] for r in open_package.number_claims(rows)] == ["C2", "C1", "C3"]


def test_checks_come_from_the_package_merged_last(repo):
    merged(repo, "T1", "true", 200)
    merged(repo, "T2", "test -d .", 100)
    write_package(repo, "T3", text=BASE_PKG.format(id="T3", report="r.md").replace('["true"]', '["exit 9"]'))
    got = open_package.open_package(repo, {k: v for k, v in REQUEST.items() if k != "checks"})
    assert (got["id"], got["checks"], got["checks_from"]) == ("T4", ["true"], "T1")


def test_an_id_whose_branch_or_ledger_is_left_over_is_not_used_again(repo):
    git(repo, "branch", "pkg/T1")
    write(os.path.join(repo, ".planning", "ledger", "T2.md"), "# T2\n")
    assert open_package.open_package(repo, REQUEST)["id"] == "T3"


def test_two_callers_cannot_write_the_same_package(repo, monkeypatch):
    open_package.open_package(repo, REQUEST)
    path = package_file.find(repo, "T1")
    before = Path(path).read_text(encoding="utf-8")
    monkeypatch.setattr(open_package, "next_id", lambda _repo: "T1")
    with pytest.raises(open_package.Refuse, match="meanwhile"):
        open_package.open_package(repo, REQUEST)
    assert Path(path).read_text(encoding="utf-8") == before


def test_a_field_code_fills_in_is_refused_by_name(repo):
    res = run_script("open_package.py", repo, json.dumps({**REQUEST, "base": "dev"}))
    assert (res.returncode, res.stderr) == (2, "open_package: unknown field: base\n")
    assert not os.path.exists(os.path.join(repo, ".planning", "ledger"))


def test_a_doubt_reaches_the_report_and_a_blank_answer_does_not_count():
    pkg = {"id": "T1", "objective": "o", "branch": "b", "contract": [{"id": "C1", "claim": "a"}], "specs": ["s.md#A"]}
    shown = {"C1": "seen", "s.md#A": "done", "doubt": "not on Windows"}
    own_work.check_shown(pkg, shown)
    assert "## Open doubt\n\nnot on Windows\n" in own_work.report_text(pkg, shown, "abc", ["a"])
    with pytest.raises(own_work.Refuse, match="s.md#A"):
        own_work.check_shown(pkg, {"C1": "seen", "s.md#A": " "})
