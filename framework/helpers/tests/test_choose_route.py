import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

sys.path.insert(0, HELPERS_DIR)
import checks_record
import choose_route

SMALL = {"implementation": {"size": "small"}}


def pkg(risk="LOW", **extra):
    return dict(id="T1", risk=risk, **extra)


def gate(repo, result):
    checks_record.record_gate(repo, "T1", "abc", result, [])


def test_high(repo):
    assert choose_route.choose(pkg("HIGH"), repo) == ("high-risk", "risk tier HIGH")


def test_plan_is_high(repo):
    assert choose_route.choose(pkg("LOW", plan="p.md"), repo) == ("high-risk", "one of several packages in plan p.md")


def test_high_beats_plan(repo):
    assert choose_route.choose(pkg("HIGH", plan="p.md"), repo)[1] == "risk tier HIGH"


def test_medium(repo):
    assert choose_route.choose(pkg("MEDIUM"), repo) == ("medium-risk", "risk tier MEDIUM")


def test_plan_beats_medium(repo):
    assert choose_route.choose(pkg("MEDIUM", plan="p.md"), repo)[0] == "high-risk"


def test_low_is_low_risk(repo):
    assert choose_route.choose(pkg(), repo) == ("low-risk", "risk tier LOW")


def test_low_with_passing_gate_is_low_risk(repo):
    gate(repo, "PASS")
    assert choose_route.choose(pkg(), repo) == ("low-risk", "risk tier LOW")


@pytest.mark.parametrize("result", ["FAIL", "UNMEASURED"])
def test_low_with_bad_gate_is_medium(repo, result):
    gate(repo, result)
    assert choose_route.choose(pkg(), repo) == ("medium-risk", f"LOW work raised by the automatic gate: {result}")


def test_gate_does_not_lower_or_change_medium_and_high(repo):
    gate(repo, "FAIL")
    assert choose_route.choose(pkg("MEDIUM"), repo)[1] == "risk tier MEDIUM"
    assert choose_route.choose(pkg("HIGH"), repo)[1] == "risk tier HIGH"


def test_package_raises(repo):
    route, reason = choose_route.choose(pkg(route="high-risk"), repo)
    assert route == "high-risk"
    assert reason == "raised by the package (computed low-risk: risk tier LOW)"


def test_package_equal_keeps_reason(repo):
    assert choose_route.choose(pkg("MEDIUM", route="medium-risk"), repo) == ("medium-risk", "risk tier MEDIUM")


def test_package_lower_refused(repo):
    with pytest.raises(choose_route.RouteError) as ctx:
        choose_route.choose(pkg("HIGH", route="low-risk"), repo)
    assert (
        str(ctx.value)
        == "package route low-risk is below the computed high-risk (risk tier HIGH); a route can only be raised"
    )


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


def test_load_models(tmp_path):
    path = str(tmp_path / "m.yaml")
    write(path, "implementation:\n  size: small\n")
    assert choose_route.load_models(path) == SMALL
    write(path, "a: [unclosed\n")
    with pytest.raises(choose_route.RouteError):
        choose_route.load_models(path)
    with pytest.raises(choose_route.RouteError):
        choose_route.load_models(str(tmp_path / "none.yaml"))


@pytest.fixture
def cli(tmp_path):
    repo = make_repo(str(tmp_path))
    models = str(tmp_path / "models.yaml")
    write(models, "implementation:\n  size: large\n")
    write_package(repo, "T1", text=BASE_PKG.format(id="T1", report="/srv/r.md"))
    return SimpleNamespace(repo=repo, models=models)


def test_prints_route(cli):
    res = run_script("choose_route.py", cli.models, cli.repo, "T1")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "low-risk (risk tier LOW)"


def test_size_is_ignored(cli):
    write(cli.models, "implementation:\n  size: small\n")
    assert run_script("choose_route.py", cli.models, cli.repo, "T1").stdout.strip() == "low-risk (risk tier LOW)"
    write(cli.models, "implementation: {}\n")
    assert run_script("choose_route.py", cli.models, cli.repo, "T1").returncode == 0


def test_gate_record_read_by_cli(cli):
    gate(cli.repo, "UNMEASURED")
    res = run_script("choose_route.py", cli.models, cli.repo, "T1")
    assert res.stdout.strip() == "medium-risk (LOW work raised by the automatic gate: UNMEASURED)"


def test_bad_models_exit_2(cli):
    write(cli.models, "a: [unclosed\n")
    res = run_script("choose_route.py", cli.models, cli.repo, "T1")
    assert res.returncode == 2
    assert "choose_route: invalid YAML" in res.stderr


def test_unknown_package_and_usage(cli):
    assert run_script("choose_route.py", cli.models, cli.repo, "NOPE").returncode == 2
    assert run_script("choose_route.py", cli.models).returncode == 2


def test_a_raise_by_the_gate_sticks_after_a_later_pass(repo):
    gate(repo, "FAIL")
    gate(repo, "PASS")
    assert choose_route.choose(pkg(), repo)[0] == "medium-risk"
