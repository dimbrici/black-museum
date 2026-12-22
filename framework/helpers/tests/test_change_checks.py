"""The editable list of checks on a finished change (change_checks.py and roles/checks.yaml)."""

import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, git, write, write_package
from test_check_report import GOOD_REPORT, KeptEnv, StagedEnv

sys.path.insert(0, HELPERS_DIR)
import change_checks

SHIPPED = os.path.join(HELPERS_DIR, "..", "roles", "checks.yaml")
AWS_KEY = "key = 'AKIA" + "ABCDEFGHIJKLMNOP'\n"
CRAP_ON_HEAD = """if grep -q bad src/a.py; then
echo '{:entries [{:name "f", :namespace "m", :crap 20.0}]}' > .metrics/crap.edn
else echo '{:entries []}' > .metrics/crap.edn; fi"""


@pytest.fixture
def kept(tmp_path):
    return KeptEnv(str(tmp_path))


@pytest.fixture
def staged(tmp_path):
    return StagedEnv(str(tmp_path))


def set_list(repo, text):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), text)


def listing(**then):
    """The shipped list with some checks left out (None) or given another `then`."""
    entries = {name: check.then for name, check in change_checks.BUILT_IN.items()} | then
    lines = [f"  - use: {name}\n    then: {value}\n" for name, value in entries.items() if value]
    return "checks:\n" + "".join(lines) if lines else "checks: []\n"


# ---- one planted fault per check: refused with the check listed, let through without it ----


def fault_claims(env):
    sha = git(env.repo, "rev-parse", "pkg/T1").stdout.strip()
    env.write_report(GOOD_REPORT.replace("C1 holds: a works.", "It works.").format(sha=sha), sha=sha)


def fault_specs(env):
    env.set_specs('specs: [".planning/specs/s.md#Feature Z"]')


def fault_regression(env):
    env.reg("true")


def fault_baseline(env):
    env.write_pkg("refactor:\n  metric: lines\n  measure: 'echo 4'\n")


FAULTS = {
    "claims": fault_claims,
    "specs": fault_specs,
    "tests-kept": lambda env: env.on_branch(delete=["tests/test_a.py"]),
    "regression": fault_regression,
    "baseline": fault_baseline,
    "owned": lambda env: env.on_branch(files=[("other.txt", "x\n")]),
    "secrets": lambda env: env.on_branch(files=[("src/a.py", AWS_KEY)]),
}


@pytest.mark.parametrize("name", FAULTS)
def test_a_planted_fault_is_refused_until_its_check_leaves_the_list(kept, name):
    FAULTS[name](kept)
    kept.assert_fail(name)

    set_list(kept.repo, listing(**{name: None}))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout + res.stderr
    assert f" {name}:" not in res.stdout
    assert f"note checks off: {name}\n" in res.stdout


def test_a_red_battery_is_refused_until_its_check_leaves_the_list(staged):
    staged.pkg(checks='["exit 3"]')
    staged.stage("src/a.py", "x = 2\n")
    res = staged.run()
    assert res.returncode == 1
    assert "FAIL battery: `exit 3` exits 3" in res.stdout

    set_list(staged.repo, listing(battery=None))
    res = staged.run()
    assert res.returncode == 0
    assert "note checks off: battery\n" in res.stdout


def test_every_built_in_check_has_a_planted_fault():
    assert set(FAULTS) | {"battery", "metrics"} == set(change_checks.BUILT_IN)


# ---- the list decides what a finding leads to ----


def test_a_check_turned_into_a_note_reports_and_lets_the_change_through(kept):
    FAULTS["owned"](kept)
    set_list(kept.repo, listing(owned="note"))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "note owned: outside contract: other.txt\n" in res.stdout


def test_metrics_turned_into_refuse_blocks_new_findings(kept):
    kept.set_tools(crapper=CRAP_ON_HEAD)
    kept.on_branch(files=[("src/a.py", "bad = 1\n")])
    set_list(kept.repo, listing(metrics="refuse"))
    res = kept.assert_fail("metrics")
    assert "1 new finding(s): crap: m f 20.0 (new)" in res.stdout


def test_a_refusing_check_that_cannot_run_stops_with_its_name(kept):
    os.remove(os.path.join(kept.bin, "crapper"))
    if shutil.which("crapper", path=os.environ["PATH"]):
        pytest.skip("a real crapper is installed")
    set_list(kept.repo, listing(metrics="refuse"))
    res = kept.run_check()
    assert res.returncode == 2, res.stdout
    assert "check_report: check 'metrics' could not run: not measured: crapper is not installed" in res.stderr


def test_the_order_of_the_list_does_not_change_the_outcome(kept):
    FAULTS["owned"](kept)
    names = [f"  - use: {n}\n    then: {c.then}\n" for n, c in change_checks.BUILT_IN.items()]
    set_list(kept.repo, "checks:\n" + "".join(names))
    forward = kept.run_check()
    set_list(kept.repo, "checks:\n" + "".join(reversed(names)))
    backward = kept.run_check()
    assert forward.returncode == backward.returncode == 1
    assert sorted(forward.stdout.splitlines()) == sorted(backward.stdout.splitlines())


def test_checks_that_ask_whether_the_work_is_finished_cannot_be_removed(kept):
    set_list(kept.repo, "checks: []\n")
    os.remove(kept.report)
    res = kept.run_check()
    assert res.returncode == 1
    assert "FAIL result:" in res.stdout


# ---- where the list comes from ----


def test_without_a_file_every_check_is_on(kept):
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "checks off" not in res.stdout


def test_the_shipped_file_is_the_default_list():
    with open(SHIPPED, encoding="utf-8") as fh:
        shipped = fh.read()
    assert change_checks.parse(shipped) == change_checks.default_list()


def test_the_branch_cannot_loosen_the_list(kept):
    kept.on_branch(files=[("other.txt", "x\n")])
    git(kept.repo, "checkout", "-q", "pkg/T1")
    set_list(kept.repo, "checks: []\n")
    git(kept.repo, "add", "-f", change_checks.LIST_RELATIVE)
    git(kept.repo, "commit", "-q", "-m", "loosen the list")
    git(kept.repo, "checkout", "-q", "main")
    sha = git(kept.repo, "rev-parse", "pkg/T1").stdout.strip()
    kept.write_report(GOOD_REPORT.format(sha=sha), sha=sha)
    assert not os.path.exists(os.path.join(kept.repo, change_checks.LIST_RELATIVE))
    res = kept.run_check()
    assert res.returncode == 1
    assert "FAIL owned:" in res.stdout


@pytest.mark.parametrize(
    "text, problem",
    [
        ("checks: [\n", "invalid YAML"),
        ("", "must hold `checks:`"),
        ("checks: owned\n", "must hold `checks:`"),
        ("check: []\n", "must hold `checks:`"),
        ("checks: []\nextra: 1\n", "must hold `checks:`"),
        ("checks: [owned]\n", "entry 1 must be a mapping with `use` and `then`"),
        ("checks: [{use: owned}]\n", "entry 1 must be a mapping with `use` and `then`"),
        ("checks: [{use: owned, then: refuse, paths: [a]}]\n", "entry 1 must be a mapping with `use` and `then`"),
        ("checks: [{use: ownd, then: refuse}]\n", "entry 1: no built-in check 'ownd'"),
        ("checks: [{use: [owned], then: refuse}]\n", "entry 1: no built-in check"),
        ("checks: [{use: owned, then: warn}]\n", "entry 1: `then` must be refuse or note, got 'warn'"),
        ("checks: [{use: owned, then: refuse}, {use: owned, then: note}]\n", "entry 2: 'owned' is listed twice"),
    ],
)
def test_a_list_with_a_mistake_stops_the_check(kept, text, problem):
    set_list(kept.repo, text)
    res = kept.run_check()
    assert res.returncode == 2
    assert f"check_report: {change_checks.LIST_RELATIVE}: {problem}" in res.stderr
    assert res.stdout == ""


def test_the_fast_track_reads_the_same_list(staged):
    staged.stage("README.md", "changed\n")
    assert staged.run().returncode == 1
    set_list(staged.repo, listing(owned=None))
    res = staged.run()
    assert res.returncode == 0, res.stdout
    assert "note checks off: owned\n" in res.stdout
    assert staged.record()["gate"]["result"] == "PASS"


def test_checks_that_need_a_report_do_not_run_on_the_fast_track(staged):
    staged.stage("src/a.py", "x = 2\n")
    out = staged.run().stdout
    assert " claims:" not in out and " specs:" not in out


def test_the_battery_does_not_run_at_a_worker_handoff(kept):
    """As before the list: the merge runs a worker's battery."""
    write_package(kept.repo, "T1", text=BASE_PKG.format(id="T1", report=kept.report).replace('["true"]', '["exit 3"]'))
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert " battery:" not in res.stdout
