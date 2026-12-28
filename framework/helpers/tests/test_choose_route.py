import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write_package

sys.path.insert(0, HELPERS_DIR)
import checks_record
import choose_route


def pkg(risk="LOW", **extra):
    return dict(id="T1", risk=risk, **extra)


def test_high(repo):
    assert choose_route.choose(pkg("HIGH")) == ("high-risk", "risk tier HIGH")


def test_plan_is_high(repo):
    assert choose_route.choose(pkg("LOW", plan="p.md")) == ("high-risk", "one of several packages in plan p.md")


def test_high_beats_plan(repo):
    assert choose_route.choose(pkg("HIGH", plan="p.md"))[1] == "risk tier HIGH"


def test_medium(repo):
    assert choose_route.choose(pkg("MEDIUM")) == ("medium-risk", "risk tier MEDIUM")


def test_plan_beats_medium(repo):
    assert choose_route.choose(pkg("MEDIUM", plan="p.md"))[0] == "high-risk"


def test_low_is_low_risk(repo):
    assert choose_route.choose(pkg()) == ("low-risk", "risk tier LOW")


def test_package_raises(repo):
    route, reason = choose_route.choose(pkg(route="high-risk"))
    assert route == "high-risk"
    assert reason == "raised by the package (computed low-risk: risk tier LOW)"


def test_package_equal_keeps_reason(repo):
    assert choose_route.choose(pkg("MEDIUM", route="medium-risk")) == ("medium-risk", "risk tier MEDIUM")


def test_package_lower_refused(repo):
    with pytest.raises(choose_route.RouteError) as ctx:
        choose_route.choose(pkg("HIGH", route="low-risk"))
    assert (
        str(ctx.value)
        == "package route low-risk is below the computed high-risk (risk tier HIGH); a route can only be raised"
    )


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


@pytest.fixture
def cli(tmp_path):
    repo = make_repo(str(tmp_path))
    write_package(repo, "T1", text=BASE_PKG.format(id="T1", report="/srv/r.md"))
    return repo


def test_prints_route(cli):
    res = run_script("choose_route.py", cli, "T1")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "low-risk (risk tier LOW)"


def test_recorded_metrics_do_not_move_the_route(cli):
    checks_record.record(cli, "T1", "metrics", commit="abc", result="UNMEASURED", findings=["x"])
    res = run_script("choose_route.py", cli, "T1")
    assert res.stdout.strip() == "low-risk (risk tier LOW)"


def test_unknown_package_and_usage(cli):
    assert run_script("choose_route.py", cli, "NOPE").returncode == 2
    assert run_script("choose_route.py", cli).returncode == 2


# ---- raised by a check on the finished change ----


def raise_to(repo, route, risk="LOW", why="touches: a"):
    choose_route.raise_to(repo, pkg(risk), route, [why], "c1")


def test_nothing_raised_is_the_starting_route(repo):
    assert choose_route.current(repo, pkg("MEDIUM")) == ("medium-risk", "risk tier MEDIUM")


def test_a_raise_moves_the_route_up(repo):
    raise_to(repo, "medium-risk")
    assert choose_route.current(repo, pkg()) == ("medium-risk", "raised from low-risk by touches: a")


def test_a_raise_never_lowers_the_route(repo):
    raise_to(repo, "medium-risk")
    assert choose_route.current(repo, pkg("HIGH")) == ("high-risk", "risk tier HIGH")
    raise_to(repo, "high-risk")
    raise_to(repo, "medium-risk", why="later")
    assert choose_route.current(repo, pkg())[0] == "high-risk"


def test_another_model_family_is_for_high_risk_and_for_a_raise_to_it(repo):
    assert choose_route.needs_other_family(repo, pkg("HIGH"))
    assert not choose_route.needs_other_family(repo, pkg(plan="p.md"))
    raise_to(repo, "medium-risk")
    assert not choose_route.needs_other_family(repo, pkg())
    raise_to(repo, "high-risk")
    assert choose_route.needs_other_family(repo, pkg(plan="p.md"))
