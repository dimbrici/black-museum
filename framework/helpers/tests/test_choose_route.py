import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

sys.path.insert(0, HELPERS_DIR)
import choose_route

SMALL = {"implementation": {"size": "small"}}
LARGE = {"implementation": {"size": "large"}}


def pkg(risk="LOW", **extra):
    return dict(risk=risk, **extra)


def test_high():
    assert choose_route.choose(pkg("HIGH"), {}) == ("high-risk", "risk tier HIGH")


def test_plan_is_high():
    assert choose_route.choose(pkg("LOW", plan="p.md"), {}) == ("high-risk", "one of several packages in plan p.md")


def test_high_beats_plan():
    assert choose_route.choose(pkg("HIGH", plan="p.md"), {})[1] == "risk tier HIGH"


def test_medium_needs_no_size():
    assert choose_route.choose(pkg("MEDIUM"), {}) == ("medium-risk", "risk tier MEDIUM")


def test_plan_beats_medium():
    assert choose_route.choose(pkg("MEDIUM", plan="p.md"), {})[0] == "high-risk"


def test_low_small():
    assert choose_route.choose(pkg(), SMALL) == ("medium-risk", "LOW work on a small implementation model")


def test_low_large():
    assert choose_route.choose(pkg(), LARGE) == ("low-risk", "risk tier LOW on a large implementation model")


def test_size_missing_or_bad():
    for models in ({}, {"implementation": {}}, {"implementation": {"size": "huge"}}, {"implementation": "x"}):
        with pytest.raises(choose_route.RouteError) as ctx:
            choose_route.choose(pkg(), models)
        assert str(ctx.value) == "models.yaml: the implementation route needs size: small or size: large"


def test_package_raises():
    route, reason = choose_route.choose(pkg(route="high-risk"), LARGE)
    assert route == "high-risk"
    assert reason == "raised by the package (computed low-risk: risk tier LOW on a large implementation model)"


def test_package_equal_keeps_reason():
    assert choose_route.choose(pkg("MEDIUM", route="medium-risk"), {}) == ("medium-risk", "risk tier MEDIUM")


def test_package_lower_refused():
    with pytest.raises(choose_route.RouteError) as ctx:
        choose_route.choose(pkg("HIGH", route="low-risk"), {})
    assert str(ctx.value) == "package route low-risk is below the computed high-risk (risk tier HIGH); a route can only be raised"


def test_load_models(tmp_path):
    path = os.path.join(str(tmp_path), "m.yaml")
    write(path, "implementation:\n  size: small\n")
    assert choose_route.load_models(path) == SMALL
    write(path, "a: [unclosed\n")
    with pytest.raises(choose_route.RouteError):
        choose_route.load_models(path)
    with pytest.raises(choose_route.RouteError):
        choose_route.load_models(os.path.join(str(tmp_path), "none.yaml"))


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


@pytest.fixture
def models(tmp_path):
    path = os.path.join(str(tmp_path), "models.yaml")
    write(path, "implementation:\n  size: large\n")
    return path


@pytest.fixture
def cli_repo(repo):
    write_package(repo, "T1", text=BASE_PKG.format(id="T1", report="/srv/r.md"))
    return repo


def test_prints_route(models, cli_repo):
    res = run_script("choose_route.py", models, cli_repo, "T1")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "low-risk (risk tier LOW on a large implementation model)"


def test_problem_exit_2(models, cli_repo):
    write(models, "implementation: {}\n")
    res = run_script("choose_route.py", models, cli_repo, "T1")
    assert res.returncode == 2
    assert "choose_route: models.yaml: the implementation route needs size" in res.stderr


def test_unknown_package_and_usage(models, cli_repo):
    assert run_script("choose_route.py", models, cli_repo, "NOPE").returncode == 2
    assert run_script("choose_route.py", models).returncode == 2
