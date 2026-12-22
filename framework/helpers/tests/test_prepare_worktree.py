import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, git, make_repo, run_script, write

sys.path.insert(0, HELPERS_DIR)
import package_file
import prepare_worktree


def add(repo, pkg_id="T1", extra=""):
    text = BASE_PKG.format(id=pkg_id, report=f".planning/ledger/{pkg_id}-report.md") + extra
    write(os.path.join(repo, ".planning", "ledger", f"{pkg_id}.package.yaml"), text)


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


def test_creates_branch_and_worktree_beside_the_repo(repo):
    add(repo)
    out = prepare_worktree.prepare(repo, "T1")
    expected = os.path.join(os.path.dirname(repo), "repo.worktrees", "T1")
    assert out == {"worktree": expected, "branch": "pkg/T1", "created": True}
    assert git(expected, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "pkg/T1"


def test_records_the_path_in_the_package_file(repo):
    add(repo)
    prepare_worktree.prepare(repo, "T1")
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert pkg["worktree"] == os.path.join(os.path.dirname(repo), "repo.worktrees", "T1")


def test_running_twice_changes_nothing(repo):
    add(repo)
    first = prepare_worktree.prepare(repo, "T1")
    second = prepare_worktree.prepare(repo, "T1")
    assert second == {**first, "created": False}


def test_uses_the_package_worktree_path(repo, tmp_path):
    target = str(tmp_path / "elsewhere" / "wt")
    add(repo, extra=f"worktree: {target}\n")
    out = prepare_worktree.prepare(repo, "T1")
    assert out["worktree"] == target and out["created"] is True


def test_reuses_an_existing_branch(repo):
    add(repo)
    git(repo, "branch", "pkg/T1")
    assert prepare_worktree.prepare(repo, "T1")["created"] is True


def test_refuses_a_path_that_is_not_a_worktree(repo):
    add(repo)
    os.makedirs(os.path.join(os.path.dirname(repo), "repo.worktrees", "T1"))
    with pytest.raises(prepare_worktree.Refuse, match="not a worktree"):
        prepare_worktree.prepare(repo, "T1")


def test_refuses_a_worktree_on_another_branch(repo):
    add(repo)
    target = os.path.join(os.path.dirname(repo), "repo.worktrees", "T1")
    git(repo, "worktree", "add", "-b", "other", target, "main")
    with pytest.raises(prepare_worktree.Refuse, match="not on pkg/T1"):
        prepare_worktree.prepare(repo, "T1")


def test_refuses_a_missing_base(repo):
    add(repo)
    git(repo, "branch", "-m", "main", "trunk")
    with pytest.raises(prepare_worktree.Refuse, match="base branch main"):
        prepare_worktree.prepare(repo, "T1")


def test_cli_prints_json_and_reports_problems(repo):
    add(repo)
    res = run_script("prepare_worktree.py", repo, "T1")
    assert res.returncode == 0 and json.loads(res.stdout)["created"] is True
    bad = run_script("prepare_worktree.py", repo, "NOPE")
    assert bad.returncode == 2 and "prepare_worktree:" in bad.stderr


def test_python_cache_is_ignored_in_the_main_tree_and_the_worktree(repo):
    add(repo)
    prepare_worktree.prepare(repo, "T1")
    worktree = prepare_worktree.prepare(repo, "T1")["worktree"]
    for tree in (repo, worktree):
        write(os.path.join(tree, "src", "__pycache__", "a.pyc"), "x")
        assert "__pycache__" not in git(tree, "status", "--porcelain", "--untracked-files=all").stdout
    with open(os.path.join(repo, ".git", "info", "exclude")) as handle:
        assert handle.read().splitlines().count("__pycache__/") == 1
