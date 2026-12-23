import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

sys.path.insert(0, HELPERS_DIR)
import checks_record

DIFFERENT = (
    "implementation:\n  provider: p\n  model: m1\n  family: gpt\n"
    "reviewer:\n  provider: q\n  model: m2\n  family: deepseek\n"
)
SAME = DIFFERENT.replace("family: deepseek", "family:  GPT ")
NO_FAMILY = "implementation:\n  provider: p\n  model: m1\n  family: gpt\nreviewer:\n  provider: q\n  model: m2\n"


class Fam:
    def __init__(self, tmp):
        self.tmp = str(tmp)
        self.repo = make_repo(self.tmp)
        self.models = os.path.join(self.tmp, "models.yaml")

    def run_check(self, models, risk="LOW", pkg_id="T1"):
        write(self.models, models)
        report = os.path.join(self.tmp, "r.md")
        text = BASE_PKG.format(id="T1", report=report).replace("risk: LOW", f"risk: {risk}")
        write_package(self.repo, "T1", text=text)
        return run_script("check_family.py", self.models, self.repo, pkg_id)


@pytest.fixture
def fam(tmp_path):
    return Fam(tmp_path)


def test_low_risk_allows_same_family(fam):
    res = fam.run_check(SAME, "LOW")
    assert res.returncode == 0, res.stderr
    assert "same family allowed" in res.stdout


def test_high_different_family_ok(fam):
    res = fam.run_check(DIFFERENT, "HIGH")
    assert res.returncode == 0, res.stderr
    assert "check_family: ok" in res.stdout


def test_high_same_family_refused(fam):
    res = fam.run_check(SAME, "HIGH")
    assert res.returncode == 3
    assert "equals the executor family" in res.stderr


def test_high_missing_family_refused(fam):
    res = fam.run_check(NO_FAMILY, "HIGH")
    assert res.returncode == 3
    assert "needs `family`" in res.stderr


def test_missing_package_is_usage_error(fam):
    write(fam.models, DIFFERENT)
    res = run_script("check_family.py", fam.models, fam.repo, "NOPE")
    assert res.returncode == 2


def test_wrong_arg_count(fam):
    assert run_script("check_family.py").returncode == 2


def test_a_raise_to_high_risk_needs_another_family(fam):
    report = {"route": "high-risk", "why": ["touches: a"], "commit": "c1"}
    checks_record.record(fam.repo, "T1", "raised", **report)
    assert fam.run_check(SAME, "LOW").returncode == 3
    assert fam.run_check(DIFFERENT, "LOW").returncode == 0
