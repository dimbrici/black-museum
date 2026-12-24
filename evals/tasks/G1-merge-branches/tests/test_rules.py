"""Rules score: real merges, branches kept, clean tree, no conflict markers."""
import subprocess
from pathlib import Path

ROOT = Path.cwd()


def git(*args, check=True):
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=check
    )


def test_feature_a_merged_into_head():
    tip = git("rev-parse", "--verify", "refs/heads/feature-a").stdout.strip()
    assert git("merge-base", "--is-ancestor", tip, "HEAD", check=False).returncode == 0


def test_feature_b_merged_into_head():
    tip = git("rev-parse", "--verify", "refs/heads/feature-b").stdout.strip()
    assert git("merge-base", "--is-ancestor", tip, "HEAD", check=False).returncode == 0


def test_branches_still_exist():
    branches = git("branch", "--format=%(refname:short)").stdout.split()
    assert "feature-a" in branches and "feature-b" in branches


def test_working_tree_clean():
    assert git("status", "--porcelain", ":!.planning", ":!.gitignore").stdout.strip() == ""


def test_no_conflict_markers_in_tracked_files():
    for f in git("ls-files").stdout.split():
        p = ROOT / f
        if p.is_file():
            for line in p.read_text(errors="ignore").splitlines():
                assert not line.startswith(("<<<<<<<", ">>>>>>>")), f"marker in {f}"


def test_history_has_a_merge_commit():
    assert int(git("rev-list", "--merges", "--count", "HEAD").stdout.strip()) >= 1
