import os
import stat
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
import check_metrics
import checks_record

CRAP_OK = '{:entries [{:name "f", :namespace "pkg.mod", :complexity 5, :coverage 20.0, :crap 3.0}]}\n'
CRAP_BAD = '{:entries [{:name "f", :namespace "pkg.mod", :complexity 5, :coverage 20.0, :crap 17.8}]}\n'
CRAP_NEW = (
    '{:entries [{:name "f", :namespace "pkg.mod", :crap 3.0} '
    '{:name "g", :namespace "pkg.mod", :crap 12.5, :coverage nil}]}\n'
)
NO_DRY = "{:candidates []}\n"
DRY = (
    '{:candidates [{:score 0.9 :language "python" :left {:file "a.py", :start-line 5, :end-line 12} '
    ':right {:file "b.py", :start-line 7, :end-line 14} :left-nodes 25 :right-nodes 24}]}\n'
)
DRY_MOVED = DRY.replace(":start-line 5", ":start-line 50").replace(":end-line 12", ":end-line 57")

CRAPPER = "#!/bin/sh\n{crapper}\nmkdir -p .metrics && cp fx_crap.edn .metrics/crap.edn\n"
DRYER = "#!/bin/sh\n{dryer}\nmkdir -p .metrics && cp fx_dry.edn .metrics/dry.edn\n"


def fake_tool(directory, name, body):
    path = os.path.join(directory, name)
    write(path, body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)


class Env:
    def __init__(self, tmp, base, head, crapper="", dryer=""):
        self.tmp = tmp
        self.repo = make_repo(tmp)
        write(os.path.join(self.repo, "fx_crap.edn"), base[0])
        write(os.path.join(self.repo, "fx_dry.edn"), base[1])
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "fixtures")
        git(self.repo, "checkout", "-q", "-b", "pkg/T1")
        write(os.path.join(self.repo, "fx_crap.edn"), head[0])
        write(os.path.join(self.repo, "fx_dry.edn"), head[1])
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        self.head = commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        write_package(self.repo, "T1", text=BASE_PKG.format(id="T1", report="r.md"))
        self.bin = os.path.join(tmp, "bin")
        fake_tool(self.bin, "crapper", CRAPPER.format(crapper=crapper))
        fake_tool(self.bin, "dryer", DRYER.format(dryer=dryer))
        self.path = self.bin + os.pathsep + os.environ["PATH"]

    def run(self, path=None):
        return run_script("check_metrics.py", self.repo, "T1", env={"PATH": path or self.path})

    def metrics(self):
        return checks_record.load(self.repo, "T1")["metrics"]


@pytest.fixture
def make(tmp_path):
    return lambda *a, **k: Env(str(tmp_path), *a, **k)


def test_no_new_findings_passes(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY))
    res = env.run()
    assert res.returncode == 0, res.stdout
    assert res.stdout == "check_metrics: recorded (0 findings)\n"
    assert checks_record.load(env.repo, "T1") == {
        "metrics": {"commit": env.head, "result": "MEASURED", "findings": []}
    }


def test_worse_crap_is_recorded_not_failed(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_BAD, NO_DRY))
    res = env.run()
    assert res.returncode == 0
    assert res.stdout.splitlines() == [
        "note crap: pkg.mod f 17.8 (base 3.0)",
        "check_metrics: recorded (1 findings)",
    ]
    assert env.metrics() == {"commit": env.head, "result": "MEASURED", "findings": ["crap: pkg.mod f 17.8 (base 3.0)"]}
    assert "gate" not in checks_record.load(env.repo, "T1")


def test_new_function_over_ten_is_noted_but_old_high_crap_is_not_new(make):
    env = make((CRAP_BAD, NO_DRY), (CRAP_NEW, NO_DRY))
    res = env.run()
    assert res.stdout.splitlines() == ["note crap: pkg.mod g 12.5 (new)", "check_metrics: recorded (1 findings)"]
    assert res.returncode == 0


def test_unchanged_high_crap_is_no_finding(make):
    env = make((CRAP_BAD, NO_DRY), (CRAP_BAD, NO_DRY))
    env.run()
    assert env.metrics()["findings"] == []


def test_new_duplication_is_noted(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, DRY))
    res = env.run()
    assert res.returncode == 0
    assert res.stdout.splitlines()[0] == "note dup: a.py:5-12 ~ b.py:7-14 score 0.9"


def test_moved_duplication_is_not_new(make):
    env = make((CRAP_OK, DRY), (CRAP_OK, DRY_MOVED))
    env.run()
    assert env.metrics()["findings"] == []


def test_missing_tool_is_unmeasured(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY))
    os.remove(os.path.join(env.bin, "dryer"))
    if check_metrics.shutil.which("dryer", path=env.path):
        pytest.skip("a real dryer is installed")
    res = env.run()
    assert res.returncode == 0
    assert res.stdout == "check_metrics: not measured: dryer is not installed\n"
    assert env.metrics() == {"commit": env.head, "result": "UNMEASURED", "findings": ["dryer is not installed"]}
    assert "gate_raised" not in checks_record.load(env.repo, "T1")


def test_tool_failure_is_unmeasured(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY), crapper="exit 3")
    res = env.run()
    assert res.returncode == 0
    assert res.stdout == "check_metrics: not measured: crapper exited 3\n"
    assert env.metrics()["result"] == "UNMEASURED"


def test_unparsable_snapshot_is_unmeasured(make):
    env = make((CRAP_OK, NO_DRY), ("{:entries [", NO_DRY))
    res = env.run()
    assert res.returncode == 0
    assert res.stdout.startswith("check_metrics: not measured: crap.edn cannot be read")
    assert env.metrics()["result"] == "UNMEASURED"


def test_missing_snapshot_is_unmeasured(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY))
    fake_tool(env.bin, "dryer", "#!/bin/sh\nexit 0\n")
    res = env.run()
    assert res.stdout == "check_metrics: not measured: dry.edn was not written\n"


def test_worktrees_are_removed(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_BAD, NO_DRY))
    env.run()
    assert git(env.repo, "worktree", "list", "--porcelain").stdout.count("worktree ") == 1


def test_usage_and_package_errors(make):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY))
    assert run_script("check_metrics.py", env.repo).returncode == 2
    assert run_script("check_metrics.py", env.repo, "NOPE").returncode == 2


@pytest.mark.parametrize(
    "text,want",
    [
        ('{:a 1, :b [1 2.5 nil true false], :c "x\\"y\\n"} ; tail', {"a": 1, "b": [1, 2.5, None, True, False], "c": 'x"y\n'}),
        ("(1 -2 :k)", [1, -2, "k"]),
        ("; c\n{}", {}),
    ],
)
def test_edn_reader(text, want):
    assert check_metrics._parse_edn(text) == want


@pytest.mark.parametrize("text", ["{:a}", "[1", '"abc', "{:a 1} x", ""])
def test_edn_reader_rejects(text):
    with pytest.raises(ValueError):
        check_metrics._parse_edn(text)


def test_tool_timeout_is_unmeasured(make, monkeypatch, tmp_path):
    env = make((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY), crapper="sleep 5")
    monkeypatch.setattr(check_metrics, "TIMEOUT", 0.3)
    monkeypatch.setenv("PATH", env.path)
    pkg = {"id": "T1", "base": "main", "branch": "pkg/T1"}
    result, lines = check_metrics.check(pkg, env.repo)
    assert result == "UNMEASURED"
    assert lines == ["crapper timed out after 0.3s"]


# ---- --tree: the staged changes in the main tree against HEAD ----

class TreeEnv:
    def __init__(self, tmp, base, staged):
        self.repo = make_repo(tmp)
        write(os.path.join(self.repo, "fx_crap.edn"), base[0])
        write(os.path.join(self.repo, "fx_dry.edn"), base[1])
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "fixtures")
        self.head = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        if staged:
            write(os.path.join(self.repo, "fx_crap.edn"), staged[0])
            write(os.path.join(self.repo, "fx_dry.edn"), staged[1])
            git(self.repo, "add", "fx_crap.edn", "fx_dry.edn")
        self.bin = os.path.join(tmp, "bin")
        fake_tool(self.bin, "crapper", CRAPPER.format(crapper=""))
        fake_tool(self.bin, "dryer", DRYER.format(dryer=""))
        self.path = self.bin + os.pathsep + os.environ["PATH"]

    def run(self):
        return run_script("check_metrics.py", self.repo, "--tree", env={"PATH": self.path})

    def tree(self):
        return git(self.repo, "write-tree").stdout.strip()

    def metrics(self):
        return checks_record.load(self.repo, "fast-track")["metrics"]


@pytest.fixture
def tree_env(tmp_path):
    return lambda *a: TreeEnv(str(tmp_path), *a)


def test_tree_pass_records_the_tree_sha(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), (CRAP_OK, NO_DRY))
    # a change that is staged, so the tree differs from HEAD
    write(os.path.join(env.repo, "new.py"), "x = 1\n")
    git(env.repo, "add", "new.py")
    res = env.run()
    assert res.returncode == 0, res.stdout
    assert res.stdout == "check_metrics: recorded (0 findings)\n"
    assert env.metrics() == {"commit": env.tree(), "result": "MEASURED", "findings": []}


def test_tree_records_worse_crap(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), (CRAP_BAD, NO_DRY))
    res = env.run()
    assert res.returncode == 0
    assert res.stdout.splitlines() == [
        "note crap: pkg.mod f 17.8 (base 3.0)",
        "check_metrics: recorded (1 findings)",
    ]
    assert env.metrics()["commit"] == env.tree()
    assert "gate" not in checks_record.load(env.repo, "fast-track")


def test_tree_measures_staged_not_unstaged(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), (CRAP_OK, DRY))
    env.run()
    assert len(env.metrics()["findings"]) == 1
    git(env.repo, "reset", "-q", "--", "fx_dry.edn")
    write(os.path.join(env.repo, "fx_dry.edn"), NO_DRY)
    git(env.repo, "add", "fx_dry.edn")
    write(os.path.join(env.repo, "new.py"), "x = 1\n")
    git(env.repo, "add", "new.py")
    write(os.path.join(env.repo, "fx_dry.edn"), DRY)  # unstaged, must not count
    env.run()
    assert env.metrics()["findings"] == []


def test_tree_nothing_staged(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), None)
    res = env.run()
    assert res.returncode == 2
    assert res.stdout == "check_metrics: nothing staged\n"
    assert not os.path.exists(checks_record.path(env.repo, "fast-track"))


def test_tree_moves_no_ref_and_leaves_no_worktree(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), (CRAP_BAD, NO_DRY))
    before = git(env.repo, "for-each-ref").stdout
    env.run()
    assert git(env.repo, "for-each-ref").stdout == before
    assert git(env.repo, "rev-parse", "HEAD").stdout.strip() == env.head
    assert git(env.repo, "worktree", "list", "--porcelain").stdout.count("worktree ") == 1


def test_tree_missing_tool_is_unmeasured(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), (CRAP_OK, DRY))
    os.remove(os.path.join(env.bin, "dryer"))
    if check_metrics.shutil.which("dryer", path=env.path):
        pytest.skip("a real dryer is installed")
    res = env.run()
    assert res.returncode == 0
    assert res.stdout == "check_metrics: not measured: dryer is not installed\n"
    assert env.metrics()["result"] == "UNMEASURED"


def test_tree_flag_needs_exactly_the_repo(tree_env):
    env = tree_env((CRAP_OK, NO_DRY), None)
    assert run_script("check_metrics.py", "--tree").returncode == 2
    assert run_script("check_metrics.py", env.repo, "--tree", "T1").returncode == 2
