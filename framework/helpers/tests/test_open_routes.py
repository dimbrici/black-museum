import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write

sys.path.insert(0, HELPERS_DIR)
import checks_record
import open_routes

LARGE = "implementation:\n  size: large\n"
SMALL = "implementation:\n  size: small\n"


def add(repo, pkg_id, risk="LOW", state=None):
    text = BASE_PKG.format(id=pkg_id, report=f".planning/ledger/{pkg_id}-report.md").replace("risk: LOW", f"risk: {risk}")
    write(os.path.join(repo, ".planning", "ledger", f"{pkg_id}.package.yaml"), text)
    if state:
        write(os.path.join(repo, ".planning", "ledger", f"{pkg_id}.md"), f"# {pkg_id}\n\n## {state}\n")


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


def models(repo, text):
    path = os.path.join(repo, "models.yaml")
    write(path, text)
    return path


def test_no_packages_means_nothing_open(repo):
    assert open_routes.open_routes(models(repo, LARGE), repo)[0] == {}


def test_routes_of_open_packages(repo):
    add(repo, "T1", "LOW")
    add(repo, "T2", "MEDIUM")
    add(repo, "T3", "HIGH")
    assert open_routes.open_routes(models(repo, LARGE), repo)[0] == {
        "T1": "low-risk", "T2": "medium-risk", "T3": "high-risk"}


def test_small_model_does_not_lift_low_work(repo):
    add(repo, "T1", "LOW")
    assert open_routes.open_routes(models(repo, SMALL), repo)[0] == {"T1": "low-risk"}


def test_failed_gate_lifts_low_work_to_medium(repo):
    add(repo, "T1", "LOW")
    checks_record.record_gate(repo, "T1", "abc", "UNMEASURED", [])
    assert open_routes.open_routes(models(repo, LARGE), repo)[0] == {"T1": "medium-risk"}


def test_integrated_package_is_closed(repo):
    add(repo, "T1", "HIGH", state="INTEGRATED")
    add(repo, "T2", "LOW", state="ACCEPTED")
    assert open_routes.open_routes(models(repo, LARGE), repo)[0] == {"T2": "low-risk"}


def test_unreadable_models_gives_unknown(repo):
    add(repo, "T1", "LOW")
    assert open_routes.open_routes(os.path.join(repo, "missing.yaml"), repo)[0] == {"T1": "unknown"}


def test_broken_package_gives_unknown(repo):
    write(os.path.join(repo, ".planning", "ledger", "T1.package.yaml"), "id: T1\n")
    assert open_routes.open_routes(models(repo, LARGE), repo)[0] == {"T1": "unknown"}


def test_cli_prints_json(repo):
    add(repo, "T1", "LOW")
    res = run_script("open_routes.py", models(repo, LARGE), repo)
    assert res.returncode == 0
    assert json.loads(res.stdout) == {"open": {"T1": "low-risk"}, "why": {"T1": "risk tier LOW"}}


def test_the_reason_names_the_gate(repo):
    add(repo, "T1", "LOW")
    checks_record.record_gate(repo, "T1", "abc", "FAIL", [])
    routes, why = open_routes.open_routes(models(repo, LARGE), repo)
    assert routes == {"T1": "medium-risk"}
    assert why == {"T1": "LOW work raised by the automatic gate: FAIL"}
