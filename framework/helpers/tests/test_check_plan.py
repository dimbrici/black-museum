import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, make_repo, run_script, write, write_package


class Plan:
    def __init__(self, repo):
        self.repo = repo

    def run_plan(self, **edits):
        text = BASE_PKG.format(id="T1", report="r.md")
        for old, new in edits.items():
            old = old.replace("__", " ")
            assert old in text
            text = text.replace(old, new)
        write_package(self.repo, "T1", text=text)
        return run_script("check_plan.py", self.repo, "T1")

    def bad(self, expect, **edits):
        res = self.run_plan(**edits)
        assert res.returncode == 3, res.stderr
        assert f"check_plan: {expect}\n" in res.stdout


@pytest.fixture
def plan(tmp_path):
    repo = make_repo(str(tmp_path))
    os.makedirs(os.path.join(repo, "src"))
    os.makedirs(os.path.join(repo, "tests"))
    write(os.path.join(repo, "Makefile"), "test:\n\ttrue\n")
    return Plan(repo)


def test_ok(plan):
    res = plan.run_plan()
    assert (res.returncode, res.stdout) == (0, "check_plan: ok T1\n")


def test_owned_paths(plan):
    plan.bad("owned path lib/a.py: lib does not exist", **{"src/a.py": "lib/a.py"})
    plan.bad("owned path nope/x/: nope does not exist", **{"src/a.py": "nope/x/"})
    plan.bad("owned path nope/*.py: nope does not exist", **{"src/a.py": '"nope/*.py"'})
    assert plan.run_plan(**{"src/a.py": "src/new/"}).returncode == 0
    assert plan.run_plan(**{"src/a.py": '"src/*.py"'}).returncode == 0
    assert plan.run_plan(**{"src/a.py": '"**/x"'}).returncode == 0
    assert plan.run_plan(**{"src/a.py": "README.md"}).returncode == 0


def test_protected_paths(plan):
    edit = {"risk: LOW": "risk: LOW\nprotected_paths: [lib/x.py]"}
    plan.bad("protected path lib/x.py does not exist", **edit)
    write(os.path.join(plan.repo, "lib", "x.py"), "")
    assert plan.run_plan(**edit).returncode == 0
    res = plan.run_plan(**{"risk: LOW": "risk: LOW\nprotected_paths: [gone/**]"})
    assert "protected path gone/**: gone does not exist" in res.stdout


def test_check_commands(plan):
    plan.bad("check command `nosuchtool --x`: nosuchtool not found", **{'["true"]': '["nosuchtool --x"]'})
    plan.bad("check command `./run.sh`: ./run.sh not found", **{'["true"]': '["./run.sh"]'})
    write(os.path.join(plan.repo, "run.sh"), "")
    assert plan.run_plan(**{'["true"]': '["FOO=1 ./run.sh a"]'}).returncode == 0
    res = plan.run_plan(**{'["true"]': '["echo \'x"]'})
    assert "check command `echo 'x`:" in res.stdout


def test_regression_test(plan):
    plan.bad(
        "check command `nosuchtool a`: nosuchtool not found",
        **{'evidence: "make test"}': 'evidence: "make test", regression_test: "nosuchtool a"}'},
    )


def test_make_target(plan):
    assert plan.run_plan(**{'["true"]': '["make test"]'}).returncode == 0
    assert plan.run_plan(**{'["true"]': '["make -j4"]'}).returncode == 0
    plan.bad("make target lint not in Makefile", **{'["true"]': '["make lint"]'})
    os.remove(os.path.join(plan.repo, "Makefile"))
    assert plan.run_plan(**{'["true"]': '["make lint"]'}).returncode == 0


def test_package_error(plan):
    res = run_script("check_plan.py", plan.repo, "NOPE")
    assert res.returncode == 2
    assert "check_plan: " in res.stderr
