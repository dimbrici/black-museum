import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, make_repo, run_script, write, write_package

DIFFERENT = (
    "implementation:\n  provider: p\n  model: m1\n  family: gpt\n"
    "reviewer:\n  provider: q\n  model: m2\n  family: deepseek\n"
)
SAME = DIFFERENT.replace("family: deepseek", "family:  GPT ")
NO_FAMILY = "implementation:\n  provider: p\n  model: m1\n  family: gpt\nreviewer:\n  provider: q\n  model: m2\n"


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


@pytest.fixture
def models_path(tmp_path):
    return os.path.join(str(tmp_path), "models.yaml")


def run_check(tmp_path, repo, models_path, models, risk="LOW", pkg_id="T1"):
    write(models_path, models)
    report = os.path.join(str(tmp_path), "r.md")
    text = BASE_PKG.format(id="T1", report=report).replace("risk: LOW", f"risk: {risk}")
    write_package(repo, "T1", text=text)
    return run_script("check_family.py", models_path, repo, pkg_id)


def test_low_risk_allows_same_family(tmp_path, repo, models_path):
    res = run_check(tmp_path, repo, models_path, SAME, "LOW")
    assert res.returncode == 0, res.stderr
    assert "same family allowed" in res.stdout


def test_high_different_family_ok(tmp_path, repo, models_path):
    res = run_check(tmp_path, repo, models_path, DIFFERENT, "HIGH")
    assert res.returncode == 0, res.stderr
    assert "check_family: ok" in res.stdout


def test_high_same_family_refused(tmp_path, repo, models_path):
    res = run_check(tmp_path, repo, models_path, SAME, "HIGH")
    assert res.returncode == 3
    assert "equals the executor family" in res.stderr


def test_high_missing_family_refused(tmp_path, repo, models_path):
    res = run_check(tmp_path, repo, models_path, NO_FAMILY, "HIGH")
    assert res.returncode == 3
    assert "needs `family`" in res.stderr


def test_missing_package_is_usage_error(repo, models_path):
    write(models_path, DIFFERENT)
    res = run_script("check_family.py", models_path, repo, "NOPE")
    assert res.returncode == 2


def test_wrong_arg_count():
    assert run_script("check_family.py").returncode == 2
