import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import (
    BASE_PKG,
    commit_all,
    git,
    make_repo,
    run_script,
    write,
    write_package,
)

AUTH = "## Merge authorized\n\nscope: pkg/T1 -> main\n"


def write_pkg(repo, report, checks='["true"]'):
    text = BASE_PKG.format(id="T1", report=report).replace('checks: ["true"]', f"checks: {checks}")
    write_package(repo, "T1", text=text)


def ledger(repo, text):
    write(os.path.join(repo, ".planning", "ledger", "T1.md"), "# T1\n\n" + text)


def run_merge(repo, *flags):
    return run_script("merge_package.py", repo, "T1", *flags)


def head(repo):
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def status(repo):
    return git(repo, "status", "--porcelain", "--", ".", ":(exclude).planning").stdout


def assert_refused(repo, code, text):
    before = head(repo)
    res = run_merge(repo)
    assert res.returncode == code, res.stdout + res.stderr
    assert text in res.stderr
    assert head(repo) == before
    assert status(repo) == ""
    return res


@pytest.fixture
def report(tmp_path):
    return os.path.join(str(tmp_path), "T1-report.md")


@pytest.fixture
def repo(tmp_path, report):
    t = str(tmp_path)
    repo = make_repo(t)
    git(repo, "checkout", "-q", "-b", "pkg/T1")
    write(os.path.join(repo, "src", "a.py"), "x = 1\n")
    commit_all(repo)
    git(repo, "checkout", "-q", "main")
    write_pkg(repo, report)
    ledger(repo, "## ACCEPTED\n\nreviewed\n\n" + AUTH)
    return repo


def test_check_that_writes_a_file_before_the_merge_is_refused(repo, report):
    write_pkg(repo, report, checks='["touch stray.txt"]')
    res = run_merge(repo)
    assert res.returncode == 3, res.stdout + res.stderr
    assert "checks changed the tree" in res.stderr
    assert git(repo, "log", "-1", "--format=%s").stdout.strip() == "init"


def test_check_that_edits_a_file_after_the_merge_is_refused(repo, report):
    write_pkg(repo, report, checks='["test ! -f src/a.py || echo changed >> README.md"]')
    before = head(repo)
    res = run_merge(repo)
    assert res.returncode == 3, res.stdout + res.stderr
    assert "checks changed the tree" in res.stderr
    assert head(repo) == before
    assert not os.path.exists(os.path.join(repo, ".git", "MERGE_HEAD"))


def test_ledger_and_package_files_do_not_count_as_dirty(repo):
    assert "?? .planning/" in git(repo, "status", "--porcelain").stdout
    assert run_merge(repo).returncode == 0


def test_clean_merge(repo):
    res = run_merge(repo)
    assert res.returncode == 0, res.stderr
    assert re.search(r"MERGED: T1 COMMIT=[0-9a-f]{40}", res.stdout)
    assert res.stdout.split("COMMIT=")[1].strip() == head(repo)
    assert os.path.isfile(os.path.join(repo, "src", "a.py"))
    msg = git(repo, "log", "-1", "--format=%s").stdout.strip()
    assert msg == "merge(T1): pkg/T1 into main"
    assert len(git(repo, "rev-list", "--parents", "-1", "HEAD").stdout.split()) == 3
    assert git(repo, "branch", "--list", "pkg/T1").stdout.strip() == "pkg/T1"


def test_awaiting_integration_state_ok(repo):
    ledger(repo, "## ACCEPTED\n\nx\n\n## AWAITING_INTEGRATION - queued\n\n" + AUTH)
    assert run_merge(repo).returncode == 0


def test_no_ledger_file(repo):
    os.remove(os.path.join(repo, ".planning", "ledger", "T1.md"))
    assert_refused(repo, 3, "not authorized")


def test_wrong_state(repo):
    for state in ("REVIEWING", "READY_FOR_REVIEW", "BLOCKED"):
        ledger(repo, f"## {state}\n\nx\n\n" + AUTH)
        assert_refused(repo, 3, "not authorized")


def test_last_state_wins(repo):
    ledger(repo, "## ACCEPTED\n\nx\n\n" + AUTH + "\n## BLOCKED — why\n\nx\n")
    assert_refused(repo, 3, "not authorized")


def test_no_merge_authorized_section(repo):
    ledger(repo, "## ACCEPTED\n\nx\n")
    assert_refused(repo, 3, "not authorized")


def test_scope_mismatch(repo):
    ledger(repo, "## ACCEPTED\n\nx\n\n## Merge authorized\n\nscope: pkg/T1 -> develop\n")
    assert_refused(repo, 3, "not authorized")
    ledger(repo, "## ACCEPTED\n\nx\n\n## Merge authorized\n\nscope: pkg/T2 -> main\n")
    assert_refused(repo, 3, "not authorized")


def test_authorization_text_in_non_heading_does_not_count(repo):
    ledger(repo, "## ACCEPTED\n\nMerge authorized\nscope: pkg/T1 -> main\n")
    assert_refused(repo, 3, "not authorized")


def test_already_integrated(repo):
    ledger(repo, "## INTEGRATED\n\ndone\n")
    res = run_merge(repo)
    assert res.returncode == 0
    assert "already integrated" in res.stdout
    assert not os.path.exists(os.path.join(repo, "src", "a.py"))


def test_dirty_tree(repo):
    write(os.path.join(repo, "README.md"), "dirty\n")
    before = head(repo)
    res = run_merge(repo)
    assert res.returncode == 3
    assert "not clean" in res.stderr
    assert head(repo) == before


def test_untracked_counts_as_dirty(repo):
    write(os.path.join(repo, "junk.txt"), "x")
    assert run_merge(repo).returncode == 3


def test_wrong_current_branch(repo):
    git(repo, "checkout", "-q", "-b", "other")
    before = head(repo)
    res = run_merge(repo)
    assert res.returncode == 3
    assert "on branch other" in res.stderr
    assert head(repo) == before


def test_unowned_file_in_delta(repo):
    git(repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(repo, "other", "z.py"), "1\n")
    commit_all(repo)
    git(repo, "checkout", "-q", "main")
    assert_refused(repo, 3, "other/z.py")
    assert not os.path.exists(os.path.join(repo, "src", "a.py"))


def test_protected_file_in_delta(repo, report):
    text = BASE_PKG.format(id="T1", report=report) + "protected_paths: [src/a.py]\n"
    write_package(repo, "T1", text=text)
    assert_refused(repo, 3, "src/a.py")


def test_conflict_aborts_and_leaves_tree_clean(repo):
    write(os.path.join(repo, "src", "a.py"), "x = 2\n")
    main_head = commit_all(repo)
    res = run_merge(repo)
    assert res.returncode == 4
    assert "CONFLICT T1: src/a.py -- hand back to the executor" in res.stderr
    assert head(repo) == main_head
    assert status(repo) == ""
    assert not os.path.exists(os.path.join(repo, ".git", "MERGE_HEAD"))


def test_post_merge_regression_aborts(repo, report):
    write_pkg(repo, report, checks="[\"! grep -q 'x = 1' src/a.py 2>/dev/null\"]")
    before = head(repo)
    res = run_merge(repo)
    assert res.returncode == 5, res.stderr
    assert "grep" in res.stderr
    assert head(repo) == before
    assert status(repo) == ""
    assert not os.path.exists(os.path.join(repo, "src", "a.py"))


def test_failing_before_and_after_is_a_warning(repo, report):
    write_pkg(repo, report, checks='["false"]')
    res = run_merge(repo)
    assert res.returncode == 0, res.stderr
    assert "warning" in res.stderr
    assert "MERGED: T1" in res.stdout


def test_fixed_by_merge_is_not_a_block(repo, report):
    write_pkg(repo, report, checks='["test -f src/a.py"]')
    assert run_merge(repo).returncode == 0


def test_dry_run_changes_nothing(repo, report, tmp_path):
    marker = os.path.join(str(tmp_path), "ran")
    write_pkg(repo, report, checks=f'["touch {marker}"]')
    before = head(repo)
    res = run_merge(repo, "--dry-run")
    assert res.returncode == 0, res.stderr
    assert "dry run" in res.stdout
    assert head(repo) == before
    assert status(repo) == ""
    assert not os.path.exists(marker)
    assert not os.path.exists(os.path.join(repo, "src", "a.py"))


def test_dry_run_still_refuses_unauthorized(repo):
    ledger(repo, "## REVIEWING\n\nx\n")
    res = run_merge(repo, "--dry-run")
    assert res.returncode == 3


def test_usage_and_package_errors(repo):
    assert run_script("merge_package.py").returncode == 2
    assert run_script("merge_package.py", repo, "T9").returncode == 2
