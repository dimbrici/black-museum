import os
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


class Env:
    """main has src/a.py with 106 lines of 'x'; pkg/T1 trims it to 98."""

    def __init__(self, tmp):
        self.repo = make_repo(tmp)
        write(os.path.join(self.repo, "src", "a.py"), "x\n" * 106)
        write(os.path.join(self.repo, "src", "out.txt"), "same\n")
        write(os.path.join(self.repo, "check.sh"), "exit 0\n")
        commit_all(self.repo, "base")
        git(self.repo, "checkout", "-q", "-b", "pkg/T1")
        write(os.path.join(self.repo, "src", "a.py"), "x\n" * 98)
        commit_all(self.repo, "trim")
        git(self.repo, "checkout", "-q", "main")
        self.pkg()

    def pkg(self, checks="true", **refactor):
        fields = {"metric": "lines", "measure": "wc -l < src/a.py"}
        fields.update(refactor)
        text = BASE_PKG.format(id="T1", report="/r").replace('checks: ["true"]', f"checks: [{checks!r}]")
        text += "refactor:\n" + "".join(f"  {k}: {v!r}\n" for k, v in fields.items() if v is not None)
        write_package(self.repo, "T1", text=text)

    def commit_branch(self, path, text):
        git(self.repo, "checkout", "-q", "pkg/T1")
        write(os.path.join(self.repo, path), text)
        commit_all(self.repo, "more")
        git(self.repo, "checkout", "-q", "main")

    def run(self):
        return run_script("check_baseline.py", self.repo, "T1")


@pytest.fixture
def env(tmp_path):
    return Env(str(tmp_path))


def test_no_refactor_block(env):
    write_package(env.repo, "T1")
    res = env.run()
    assert res.returncode == 2
    assert "check_baseline: " in res.stderr and "refactor" in res.stderr


def test_usage_and_package_errors(env):
    assert run_script("check_baseline.py", env.repo).returncode == 2
    res = run_script("check_baseline.py", env.repo, "NOPE")
    assert res.returncode == 2 and "check_baseline: " in res.stderr


def test_kept_and_improved(env):
    env.pkg(golden=["cat src/out.txt", "echo hi; exit 3"])
    res = env.run()
    assert res.returncode == 0, res.stdout
    assert "ok battery:" in res.stdout
    assert "ok golden:" in res.stdout
    assert "ok metric: lines: 106 -> 98 (lower is better)" in res.stdout
    assert "check_baseline: behaviour kept, metric improved" in res.stdout


def test_no_golden_line_without_golden(env):
    assert "golden" not in env.run().stdout


def test_metric_equal(env):
    env.pkg(measure="echo 5")
    res = env.run()
    assert res.returncode == 1
    assert "FAIL metric: lines: 5 -> 5 (lower is better)" in res.stdout
    assert "check_baseline: not kept (1 failed)" in res.stdout


def test_metric_worse_higher_direction(env):
    env.pkg(direction="higher")
    res = env.run()
    assert res.returncode == 1
    assert "FAIL metric: lines: 106 -> 98 (higher is better)" in res.stdout


def test_metric_higher_improves(env):
    env.pkg(direction="higher", measure="grep -c . src/a.py | awk '{print 200 - $1}'")
    assert env.run().returncode == 0


def test_golden_differs(env):
    env.commit_branch("src/out.txt", "changed\n")
    env.pkg(golden=["cat src/out.txt", "echo fine"])
    res = env.run()
    assert res.returncode == 1
    assert "FAIL golden:" in res.stdout and "cat src/out.txt" in res.stdout
    assert "echo fine" not in res.stdout.split("FAIL golden:")[1].splitlines()[0]


def test_golden_exit_code_differs(env):
    env.pkg(golden=["test -s src/out.txt && test $(wc -l < src/a.py) -gt 100"])
    res = env.run()
    assert "FAIL golden:" in res.stdout


def test_base_battery_red(env):
    env.pkg(checks="test -f nothing-here")
    res = env.run()
    assert res.returncode == 1
    assert "FAIL battery: base is red: `test -f nothing-here` exits 1; behaviour cannot be compared" in res.stdout


def test_head_battery_red(env):
    env.commit_branch("check.sh", "exit 1\n")
    env.pkg(checks="bash check.sh")
    res = env.run()
    assert res.returncode == 1
    assert "FAIL battery:" in res.stdout and "bash check.sh" in res.stdout
    assert "base is red" not in res.stdout


def test_unparsable_measure(env):
    env.pkg(measure="echo many")
    res = env.run()
    assert res.returncode == 1
    assert "FAIL metric:" in res.stdout and "base" in res.stdout


def test_measure_last_nonempty_line(env):
    env.pkg(measure="echo 'wc says'; wc -l < src/a.py; echo")
    assert env.run().returncode == 0


def test_measure_fails_on_head(env):
    env.pkg(measure="test $(wc -l < src/a.py) -gt 100 && echo 1")
    res = env.run()
    assert "FAIL metric:" in res.stdout and "head" in res.stdout
