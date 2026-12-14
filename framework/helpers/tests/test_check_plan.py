import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, make_repo, run_script, write, write_package


@pytest.fixture
def repo(tmp_path):
    repo = make_repo(str(tmp_path))
    os.makedirs(os.path.join(repo, "src"))
    os.makedirs(os.path.join(repo, "tests"))
    write(os.path.join(repo, "Makefile"), "test:\n\ttrue\n")
    return repo


def run_plan(repo, **edits):
    text = BASE_PKG.format(id="T1", report="r.md")
    for old, new in edits.items():
        old = old.replace("__", " ")
        assert old in text
        text = text.replace(old, new)
    write_package(repo, "T1", text=text)
    return run_script("check_plan.py", repo, "T1")


def bad(repo, expect, **edits):
    res = run_plan(repo, **edits)
    assert res.returncode == 3, res.stderr
    assert f"check_plan: {expect}\n" in res.stdout


def test_ok(repo):
    res = run_plan(repo)
    assert (res.returncode, res.stdout) == (0, "check_plan: ok T1\n")


def test_owned_paths(repo):
    bad(repo, "owned path lib/a.py: lib does not exist", **{"src/a.py": "lib/a.py"})
    bad(repo, "owned path nope/x/: nope does not exist", **{"src/a.py": "nope/x/"})
    bad(repo, "owned path nope/*.py: nope does not exist", **{"src/a.py": "\"nope/*.py\""})
    assert run_plan(repo, **{"src/a.py": "src/new/"}).returncode == 0
    assert run_plan(repo, **{"src/a.py": "\"src/*.py\""}).returncode == 0
    assert run_plan(repo, **{"src/a.py": "\"**/x\""}).returncode == 0
    assert run_plan(repo, **{"src/a.py": "README.md"}).returncode == 0


def test_protected_paths(repo):
    edit = {"risk: LOW": "risk: LOW\nprotected_paths: [lib/x.py]"}
    bad(repo, "protected path lib/x.py does not exist", **edit)
    write(os.path.join(repo, "lib", "x.py"), "")
    assert run_plan(repo, **edit).returncode == 0
    res = run_plan(repo, **{"risk: LOW": "risk: LOW\nprotected_paths: [gone/**]"})
    assert "protected path gone/**: gone does not exist" in res.stdout


def test_check_commands(repo):
    bad(repo, "check command `nosuchtool --x`: nosuchtool not found", **{'["true"]': '["nosuchtool --x"]'})
    bad(repo, "check command `./run.sh`: ./run.sh not found", **{'["true"]': '["./run.sh"]'})
    write(os.path.join(repo, "run.sh"), "")
    assert run_plan(repo, **{'["true"]': '["FOO=1 ./run.sh a"]'}).returncode == 0
    res = run_plan(repo, **{'["true"]': '["echo \'x"]'})
    assert "check command `echo 'x`:" in res.stdout


def test_regression_test(repo):
    bad(repo, "check command `nosuchtool a`: nosuchtool not found",
        **{"evidence: \"make test\"}": "evidence: \"make test\", regression_test: \"nosuchtool a\"}"})


def test_make_target(repo):
    assert run_plan(repo, **{'["true"]': '["make test"]'}).returncode == 0
    assert run_plan(repo, **{'["true"]': '["make -j4"]'}).returncode == 0
    bad(repo, "make target lint not in Makefile", **{'["true"]': '["make lint"]'})
    os.remove(os.path.join(repo, "Makefile"))
    assert run_plan(repo, **{'["true"]': '["make lint"]'}).returncode == 0


def test_package_error(repo):
    res = run_script("check_plan.py", repo, "NOPE")
    assert res.returncode == 2
    assert "check_plan: " in res.stderr
