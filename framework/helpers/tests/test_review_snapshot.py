import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, commit_all, make_repo, run_script, write, write_package


class Snap:
    def __init__(self, tmp):
        self.repo = make_repo(str(tmp))
        self.report = os.path.join(self.repo, "reports", "T1.md")
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        write(os.path.join(self.repo, "src", "other.py"), "y = 1\n")
        commit_all(self.repo)
        self.snap = os.path.join(str(tmp), "snap.json")
        self.pkg("LOW")

    def pkg(self, risk):
        text = BASE_PKG.format(id="T1", report=self.report).replace("risk: LOW", f"risk: {risk}")
        write_package(self.repo, "T1", text=text)

    def take(self):
        res = run_script("review_snapshot.py", self.repo, "T1", "take", self.snap)
        assert res.returncode == 0, res.stderr

    def compare(self):
        return run_script("review_snapshot.py", self.repo, "T1", "compare", self.snap)


@pytest.fixture
def snap(tmp_path):
    return Snap(tmp_path)


def test_unchanged(snap):
    snap.take()
    res = snap.compare()
    assert res.returncode == 0, res.stdout + res.stderr
    assert res.stdout.strip() == "review_snapshot: unchanged (1 files)"


def test_modified_owned_file(snap):
    snap.take()
    write(os.path.join(snap.repo, "src", "a.py"), "x = 2\n")
    res = snap.compare()
    assert res.returncode == 1
    assert "changed: src/a.py" in res.stdout
    assert "status changed" in res.stdout


def test_new_untracked_owned_file(snap):
    snap.take()
    write(os.path.join(snap.repo, "tests", "new.py"), "z\n")
    res = snap.compare()
    assert res.returncode == 1
    assert "added: tests/new.py" in res.stdout


def test_removed_owned_file(snap):
    snap.take()
    os.remove(os.path.join(snap.repo, "src", "a.py"))
    res = snap.compare()
    assert "removed: src/a.py" in res.stdout


def test_head_moved(snap):
    snap.take()
    write(os.path.join(snap.repo, "src", "other.py"), "y = 2\n")
    commit_all(snap.repo)
    res = snap.compare()
    assert res.returncode == 1
    assert "HEAD moved" in res.stdout


def test_high_risk_catches_unowned_change(snap):
    snap.take()
    write(os.path.join(snap.repo, "src", "other.py"), "y = 3\n")
    # LOW: the status line differs, but no file hash does
    assert "changed: src/other.py" not in snap.compare().stdout
    snap.pkg("HIGH")
    write(os.path.join(snap.repo, "src", "other.py"), "y = 1\n")
    snap.take()
    write(os.path.join(snap.repo, "src", "other.py"), "y = 4\n")
    res = snap.compare()
    assert res.returncode == 1
    assert "changed: src/other.py" in res.stdout


def test_low_risk_ignores_unowned_file_hash(snap):
    snap.take()
    write(os.path.join(snap.repo, "notes.txt"), "n\n")
    assert "notes.txt:" not in snap.compare().stdout
    assert "added: notes.txt" not in snap.compare().stdout


def test_planning_changes_ignored(snap):
    snap.pkg("HIGH")
    snap.take()
    write(os.path.join(snap.repo, ".planning", "ledger", "extra.md"), "n\n")
    write(os.path.join(snap.repo, ".planning", "specs", "s.md"), "# changed\n")
    res = snap.compare()
    assert res.returncode == 0, res.stdout


def test_report_inside_tree_ignored(snap):
    snap.pkg("HIGH")
    snap.take()
    write(snap.report, "IMPLEMENTATION_READY_FOR_REVIEW: T1\n")
    res = snap.compare()
    assert res.returncode == 0, res.stdout


def test_errors(snap):
    assert run_script("review_snapshot.py", snap.repo, "T1").returncode == 2
    assert run_script("review_snapshot.py", snap.repo, "T1", "bogus", snap.snap).returncode == 2
    assert run_script("review_snapshot.py", snap.repo, "NOPE", "take", snap.snap).returncode == 2
    assert snap.compare().returncode == 2
    write(snap.snap, "not json")
    assert snap.compare().returncode == 2
