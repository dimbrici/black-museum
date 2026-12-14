import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, commit_all, make_repo, run_script, write, write_package


@pytest.fixture
def review(tmp_path):
    t = str(tmp_path)
    repo = make_repo(t)
    report = os.path.join(repo, "reports", "T1.md")
    write(os.path.join(repo, "src", "a.py"), "x = 1\n")
    write(os.path.join(repo, "src", "other.py"), "y = 1\n")
    commit_all(repo)
    snap = os.path.join(t, "snap.json")
    ctx = SimpleNamespace(repo=repo, report=report, snap=snap)
    pkg(ctx, "LOW")
    return ctx


def pkg(ctx, risk):
    text = BASE_PKG.format(id="T1", report=ctx.report).replace("risk: LOW", f"risk: {risk}")
    write_package(ctx.repo, "T1", text=text)


def take(ctx):
    res = run_script("review_snapshot.py", ctx.repo, "T1", "take", ctx.snap)
    assert res.returncode == 0, res.stderr


def compare(ctx):
    return run_script("review_snapshot.py", ctx.repo, "T1", "compare", ctx.snap)


def test_unchanged(review):
    take(review)
    res = compare(review)
    assert res.returncode == 0, res.stdout + res.stderr
    assert res.stdout.strip() == "review_snapshot: unchanged (1 files)"


def test_modified_owned_file(review):
    take(review)
    write(os.path.join(review.repo, "src", "a.py"), "x = 2\n")
    res = compare(review)
    assert res.returncode == 1
    assert "changed: src/a.py" in res.stdout
    assert "status changed" in res.stdout


def test_new_untracked_owned_file(review):
    take(review)
    write(os.path.join(review.repo, "tests", "new.py"), "z\n")
    res = compare(review)
    assert res.returncode == 1
    assert "added: tests/new.py" in res.stdout


def test_removed_owned_file(review):
    take(review)
    os.remove(os.path.join(review.repo, "src", "a.py"))
    res = compare(review)
    assert "removed: src/a.py" in res.stdout


def test_head_moved(review):
    take(review)
    write(os.path.join(review.repo, "src", "other.py"), "y = 2\n")
    commit_all(review.repo)
    res = compare(review)
    assert res.returncode == 1
    assert "HEAD moved" in res.stdout


def test_high_risk_catches_unowned_change(review):
    take(review)
    write(os.path.join(review.repo, "src", "other.py"), "y = 3\n")
    # LOW: the status line differs, but no file hash does
    assert "changed: src/other.py" not in compare(review).stdout
    pkg(review, "HIGH")
    write(os.path.join(review.repo, "src", "other.py"), "y = 1\n")
    take(review)
    write(os.path.join(review.repo, "src", "other.py"), "y = 4\n")
    res = compare(review)
    assert res.returncode == 1
    assert "changed: src/other.py" in res.stdout


def test_low_risk_ignores_unowned_file_hash(review):
    take(review)
    write(os.path.join(review.repo, "notes.txt"), "n\n")
    assert "notes.txt:" not in compare(review).stdout
    assert "added: notes.txt" not in compare(review).stdout


def test_planning_changes_ignored(review):
    pkg(review, "HIGH")
    take(review)
    write(os.path.join(review.repo, ".planning", "ledger", "extra.md"), "n\n")
    write(os.path.join(review.repo, ".planning", "specs", "s.md"), "# changed\n")
    res = compare(review)
    assert res.returncode == 0, res.stdout


def test_report_inside_tree_ignored(review):
    pkg(review, "HIGH")
    take(review)
    write(review.report, "IMPLEMENTATION_READY_FOR_REVIEW: T1\n")
    res = compare(review)
    assert res.returncode == 0, res.stdout


def test_errors(review):
    assert run_script("review_snapshot.py", review.repo, "T1").returncode == 2
    assert run_script("review_snapshot.py", review.repo, "T1", "bogus", review.snap).returncode == 2
    assert run_script("review_snapshot.py", review.repo, "NOPE", "take", review.snap).returncode == 2
    assert compare(review).returncode == 2
    write(review.snap, "not json")
    assert compare(review).returncode == 2
