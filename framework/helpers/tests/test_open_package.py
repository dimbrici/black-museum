"""open_package.py and own_work.py: the edges. The whole way from opening to merge, with planted
faults, is in pi-extensions/test/own-work.test.mjs."""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import (
    BASE_PKG,
    HELPERS_DIR,
    git,
    make_repo,
    run_script,
    write,
    write_package,
)

sys.path.insert(0, HELPERS_DIR)
import change_checks
import choose_route
import open_package
import own_work
import package_file
import risk_answers

SIMPLE = {name: {"answer": "yes", "quote": "add a"} for name in risk_answers.SIMPLE}
NO = {q.name: {"answer": "no"} for q in risk_answers.QUESTIONS} | SIMPLE
REQUEST = {
    "objective": "do: the 'thing' #1",
    "risk_answers": NO,
    "owned_paths": ["src/a.py"],
    "contract": [{"claim": "a works", "evidence": "make test"}],
    "checks": ["true"],
    "specs_none": "none",
}


def yes(name, quote="its words"):
    return {**NO, name: {"answer": "yes", "quote": quote}}


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


def merged(repo, pkg_id, check, when):
    write_package(repo, pkg_id, text=BASE_PKG.format(id=pkg_id, report="r.md").replace('["true"]', f'["{check}"]'))
    ledger = os.path.join(repo, ".planning", "ledger", f"{pkg_id}.md")
    write(ledger, "# x\n\n## INTEGRATED\n\nscope: a\n")
    os.utime(ledger, (when, when))


def test_what_is_written_loads_again_whatever_the_text_holds(repo):
    open_package.open_package(repo, REQUEST)
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert pkg["objective"] == REQUEST["objective"]
    assert (pkg["base"], pkg["branch"]) == ("main", "pkg/T1")


def test_given_claim_ids_stay_and_the_others_fill_the_gaps():
    rows = [{"claim": "a"}, {"id": "C1", "claim": "b"}, {"claim": "c"}]
    assert [r["id"] for r in open_package.number_claims(rows)] == ["C2", "C1", "C3"]


def test_checks_come_from_the_package_merged_last(repo):
    merged(repo, "T1", "true", 200)
    merged(repo, "T2", "test -d .", 100)
    write_package(repo, "T3", text=BASE_PKG.format(id="T3", report="r.md").replace('["true"]', '["exit 9"]'))
    got = open_package.open_package(repo, without_checks())
    assert (got["id"], got["checks"], got["checks_from"]) == ("T4", ["true"], "T1")


def without_checks():
    return {k: v for k, v in REQUEST.items() if k != "checks"}


ASKED_CLAIM = "Everything the human asked for in the quoted messages that belongs to this objective is done, exactly as written there."
ASKED_EVIDENCE = "A test or command for each of their sentences."


def without_contract():
    return {k: v for k, v in REQUEST.items() if k != "contract"}


def test_asked_with_no_contract_gets_the_code_row_first(repo):
    got = open_package.open_package(repo, {**without_contract(), "asked": True})
    pkg = package_file.load(package_file.find(repo, got["id"]))
    assert pkg["contract"] == [{"id": "C1", "claim": ASKED_CLAIM, "evidence": ASKED_EVIDENCE}]
    assert "asked" not in pkg


def test_asked_keeps_the_orchestrators_own_decisions_after_that_row(repo):
    got = open_package.open_package(repo, {**REQUEST, "asked": True})
    pkg = package_file.load(package_file.find(repo, got["id"]))
    assert pkg["contract"] == [
        {"id": "C1", "claim": ASKED_CLAIM, "evidence": ASKED_EVIDENCE},
        {"id": "C2", "claim": "a works", "evidence": "make test"},
    ]


def test_asked_with_a_plan_adds_no_row_of_its_own(repo):
    got = open_package.open_package(repo, {**REQUEST, "asked": True, "plan": "plan.md"})
    pkg = package_file.load(package_file.find(repo, got["id"]))
    assert pkg["contract"] == [{"id": "C1", "claim": "a works", "evidence": "make test"}]


def test_not_asked_with_no_contract_is_still_refused(repo):
    with pytest.raises(open_package.Refuse, match="missing required field: contract"):
        open_package.open_package(repo, without_contract())


def test_replaces_does_not_add_the_asked_row_twice(repo):
    open_package.open_package(repo, {**without_contract(), "asked": True})
    got = open_package.open_package(repo, {"replaces": "T1", "asked": True})
    pkg = package_file.load(package_file.find(repo, got["id"]))
    assert pkg["contract"] == [{"id": "C1", "claim": ASKED_CLAIM, "evidence": ASKED_EVIDENCE}]


def test_replaces_with_a_new_contract_keeps_the_asked_row_once_and_first(repo):
    open_package.open_package(repo, {**without_contract(), "asked": True})
    decided = [{"claim": "a works", "evidence": "make test"}]
    got = open_package.open_package(repo, {"replaces": "T1", "asked": True, "contract": decided})
    pkg = package_file.load(package_file.find(repo, got["id"]))
    assert pkg["contract"] == [
        {"id": "C1", "claim": ASKED_CLAIM, "evidence": ASKED_EVIDENCE},
        {"id": "C2", "claim": "a works", "evidence": "make test"},
    ]


def set_commands(repo, commands):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), f"commands: {json.dumps(commands)}\nchecks: []\n")


def test_the_first_package_gets_the_commands_of_the_repository(repo):
    set_commands(repo, ["true"])
    got = open_package.open_package(repo, without_checks())
    assert (got["checks"], got["checks_from"]) == (["true"], None)
    assert package_file.load(package_file.find(repo, "T1"))["checks"] == ["true"]


def test_the_commands_of_the_repository_run_beside_those_of_the_package(repo):
    set_commands(repo, ["true", "test -d ."])
    got = open_package.open_package(repo, {**REQUEST, "checks": ["test -d src", "true"]})
    assert got["checks"] == ["true", "test -d .", "test -d src"]


def test_the_extra_checks_of_an_earlier_package_are_not_taken_over(repo):
    merged(repo, "T1", "test -d src", 100)
    set_commands(repo, ["true"])
    assert open_package.open_package(repo, without_checks())["checks"] == ["true"]


def test_a_correction_keeps_its_extra_checks_and_takes_the_commands_of_the_repository(repo):
    open_package.open_package(repo, {**REQUEST, "checks": ["test -d src"]})
    set_commands(repo, ["true"])
    got = open_package.open_package(repo, {"replaces": "T1", "objective": "y"})
    assert got["checks"] == ["true", "test -d src"]


BY_PATH = ["true", {"run": "test -d src", "paths": ["src/"]}, {"run": "test -d .", "paths": ["docs/", "src/b.py"]}]


@pytest.mark.parametrize(
    "owned, checks",
    [
        (["src/a.py"], ["true", "test -d src"]),
        (["docs/x.md"], ["true", "test -d ."]),
        (["src/"], ["true", "test -d src", "test -d ."]),
        (["README.md"], ["true"]),
    ],
)
def test_a_command_with_paths_runs_for_the_packages_it_concerns(repo, owned, checks):
    set_commands(repo, BY_PATH)
    assert open_package.open_package(repo, {**without_checks(), "owned_paths": owned})["checks"] == checks


def test_a_package_that_no_command_concerns_has_no_checks(repo):
    merged(repo, "T1", "exit 9", 100)
    set_commands(repo, BY_PATH[1:])
    got = open_package.open_package(repo, {**without_checks(), "owned_paths": ["README.md"]})
    assert (got["checks"], got["checks_from"]) == ([], None)
    assert package_file.load(package_file.find(repo, "T2"))["checks"] == []


def test_a_correction_chooses_the_commands_again_for_its_paths(repo):
    set_commands(repo, BY_PATH)
    open_package.open_package(repo, {**REQUEST, "checks": ["test 1 = 1"]})
    got = open_package.open_package(repo, {"replaces": "T1", "owned_paths": ["docs/x.md"]})
    assert got["checks"] == ["true", "test -d .", "test 1 = 1"]


def test_a_command_the_request_names_runs_whatever_its_paths(repo):
    set_commands(repo, BY_PATH[1:])
    got = open_package.open_package(repo, {**REQUEST, "owned_paths": ["README.md"], "checks": ["test -d src"]})
    assert got["checks"] == ["test -d src"]


def test_without_any_command_the_refusal_says_where_one_can_come_from(repo):
    request = {k: v for k, v in without_checks().items() if k != "specs_none"}
    res = run_script("open_package.py", repo, json.dumps(request))
    assert res.returncode == 2
    assert "missing required field: checks (name the commands" in res.stderr
    assert f"{change_checks.LIST_RELATIVE} lists no `commands`" in res.stderr
    assert "specs" in res.stderr, "the other problems are named in the same answer"


def test_a_mistake_in_the_list_stops_the_opening(repo):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), "commands: true\nchecks: []\n")
    res = run_script("open_package.py", repo, json.dumps(REQUEST))
    assert res.returncode == 2
    assert f"open_package: {change_checks.LIST_RELATIVE}: `commands`" in res.stderr


def test_an_id_whose_branch_or_ledger_is_left_over_is_not_used_again(repo):
    git(repo, "branch", "pkg/T1")
    write(os.path.join(repo, ".planning", "ledger", "T2.md"), "# T2\n")
    assert open_package.open_package(repo, REQUEST)["id"] == "T3"


def on_route(repo, pkg_id):
    return choose_route.current(repo, package_file.load(package_file.find(repo, pkg_id)))[0]


@pytest.mark.parametrize(
    "first, then, route",
    [
        ({"risk_answers": yes("access")}, {"risk_answers": NO}, "high-risk"),
        ({"route": "high-risk"}, {"route": "low-risk"}, "high-risk"),
        ({"risk_answers": yes("clock")}, {"risk_answers": yes("access")}, "high-risk"),
        ({}, {"objective": "x"}, "low-risk"),
    ],
)
def test_a_replacement_starts_on_the_route_the_old_package_had_reached(repo, first, then, route):
    open_package.open_package(repo, {**REQUEST, **first})
    got = open_package.open_package(repo, {"replaces": "T1", **then})
    assert got["route"] == on_route(repo, "T2") == route


def test_a_raise_by_a_check_goes_along_through_every_replacement(repo):
    open_package.open_package(repo, REQUEST)
    old = package_file.load(package_file.find(repo, "T1"))
    choose_route.raise_to(repo, old, "high-risk", ["touches: src/a.py"], "abc")
    open_package.open_package(repo, {"replaces": "T1", "route": "high-risk"})
    got = open_package.open_package(repo, {"replaces": "T2", "route": "low-risk"})
    assert (got["route"], got["reason"]) == ("high-risk", "raised from low-risk by T2, which this replaces, was on it")
    assert choose_route.needs_full_review(repo, package_file.load(package_file.find(repo, "T3")))


def test_two_callers_cannot_write_the_same_package(repo, monkeypatch):
    open_package.open_package(repo, REQUEST)
    path = package_file.find(repo, "T1")
    before = Path(path).read_text(encoding="utf-8")
    monkeypatch.setattr(open_package, "next_id", lambda _repo: "T1")
    with pytest.raises(open_package.Refuse, match="meanwhile"):
        open_package.open_package(repo, REQUEST)
    assert Path(path).read_text(encoding="utf-8") == before


def test_a_field_code_fills_in_is_refused_by_name(repo):
    res = run_script("open_package.py", repo, json.dumps({**REQUEST, "base": "dev"}))
    assert (res.returncode, res.stderr) == (2, "open_package: unknown field: base\n")
    assert not os.path.exists(os.path.join(repo, ".planning", "ledger"))


def test_a_doubt_reaches_the_report_and_a_blank_answer_does_not_count():
    pkg = {"id": "T1", "objective": "o", "branch": "b", "contract": [{"id": "C1", "claim": "a"}], "specs": ["s.md#A"]}
    shown = {"C1": "seen", "s.md#A": "done", "doubt": "not on Windows"}
    own_work.check_shown(pkg, shown)
    assert "## Open doubt\n\nnot on Windows\n" in own_work.report_text(pkg, shown, "abc", ["a"])
    with pytest.raises(own_work.Refuse, match="s.md#A"):
        own_work.check_shown(pkg, {"C1": "seen", "s.md#A": " "})


# ---- the risk comes from the answers and the paths, not from a pick ----


@pytest.mark.parametrize(
    "answers, risk, route",
    [
        (NO, "LOW", ("low-risk", "risk tier LOW")),
        (yes("clock", "the start of\nthe month"), "MEDIUM", ("medium-risk", 'risk tier MEDIUM: clock "the start of the month"')),
        (yes("same_moment"), "MEDIUM", ("medium-risk", 'risk tier MEDIUM: same_moment "its words"')),
        (yes("cannot_undo"), "HIGH", ("high-risk", 'risk tier HIGH: cannot_undo "its words"')),
        ({**yes("clock"), "access": yes("access")["access"]}, "HIGH", ("high-risk", 'risk tier HIGH: clock "its words", access "its words"')),
    ],
)
def test_the_highest_yes_sets_the_risk(repo, answers, risk, route):
    got = open_package.open_package(repo, {**REQUEST, "risk_answers": answers})
    assert (got["route"], got["reason"]) == route
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert (pkg["risk"], pkg["risk_answers"]) == (risk, answers)


@pytest.mark.parametrize(
    "answers, problem",
    [
        (
            {k: v for k, v in NO.items() if k != "access"},
            "risk_answers: access needs an answer, yes or no: Does it change who may do what, or how passwords and keys are handled?",
        ),
        (
            {k: v for k, v in NO.items() if k != "one_place"},
            "risk_answers: one_place needs an answer, yes or no: Does the task change what the program does in only one function or one command?",
        ),
        ({**NO, "clok": {"answer": "no"}}, "risk_answers: unknown question clok"),
        ({**NO, "one_place": {"answer": "yes"}}, "risk_answers: one_place is a yes, so it needs a quote: the words of the task that make it one"),
        (yes("clock", " "), "risk_answers: clock is a yes, so it needs a quote: the words of the task that make it one"),
    ],
)
def test_every_question_needs_an_answer_and_a_yes_its_words(repo, answers, problem):
    with pytest.raises(open_package.Refuse) as refused:
        open_package.open_package(repo, {**REQUEST, "risk_answers": answers})
    assert refused.value.problems == (problem,)


def test_without_answers_the_refusal_asks_every_question(repo):
    with pytest.raises(open_package.Refuse) as refused:
        open_package.open_package(repo, {**REQUEST, "risk_answers": None})
    asked = [q.ask for q in risk_answers.QUESTIONS] + list(risk_answers.SIMPLE.values())
    assert [p.split("yes or no: ")[1] for p in refused.value.problems] == asked


@pytest.mark.parametrize("missing", risk_answers.SIMPLE)
def test_low_has_to_be_earned(repo, missing):
    """No question is a yes, but the task is not shown to be simple either."""
    got = open_package.open_package(repo, {**REQUEST, "risk_answers": {**NO, missing: {"answer": "no"}}})
    assert (got["route"], got["reason"]) == ("medium-risk", f"risk tier MEDIUM: no question is a yes, but not shown to be simple ({missing})")


OWN_QUESTIONS = """questions:
  - name: money
    ask: Does it change what a customer pays?
    risk: HIGH
checks: []
"""


def test_a_repository_asks_its_own_questions(repo):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), OWN_QUESTIONS)
    with pytest.raises(open_package.Refuse) as refused:
        open_package.open_package(repo, REQUEST)
    assert "risk_answers: money needs an answer, yes or no: Does it change what a customer pays?" in refused.value.problems
    assert "risk_answers: unknown question clock" in refused.value.problems
    got = open_package.open_package(repo, {**REQUEST, "risk_answers": {**SIMPLE, "money": {"answer": "yes", "quote": "10% off"}}})
    assert (got["route"], got["reason"]) == ("high-risk", 'risk tier HIGH: money "10% off"')


def test_an_open_package_still_loads_when_a_question_leaves_the_list(repo):
    open_package.open_package(repo, REQUEST)
    write(os.path.join(repo, change_checks.LIST_RELATIVE), OWN_QUESTIONS)
    assert choose_route.current(repo, package_file.load(package_file.find(repo, "T1")))[0] == "low-risk"


def test_a_risk_picked_by_hand_is_refused(repo):
    with pytest.raises(open_package.Refuse, match="unknown field: risk"):
        open_package.open_package(repo, {**REQUEST, "risk": "LOW"})


def test_a_correction_never_lowers_the_risk(repo):
    open_package.open_package(repo, {**REQUEST, "risk_answers": yes("clock")})
    got = open_package.open_package(repo, {"replaces": "T1", "risk_answers": NO})
    assert (got["route"], got["notes"]) == ("medium-risk", ["the risk stays MEDIUM, as in T1"])
    assert open_package.open_package(repo, {"replaces": "T2", "risk_answers": yes("access")})["route"] == "high-risk"


SENSITIVE = """checks:
  - {use: touches, paths: [src/auth/, .github/], then: raise medium-risk}
  - {use: touches, paths: [src/keys.py], then: raise high-risk}
  - {use: touches, paths: [docs/], then: note}
"""


@pytest.mark.parametrize(
    "owned, answers, route",
    [
        (["src/a.py", "docs/"], NO, ("low-risk", "risk tier LOW")),
        (["src/auth/login.py"], NO, ("medium-risk", "raised from low-risk by may touch: src/auth/")),
        (["src/"], NO, ("high-risk", "raised from low-risk by may touch: src/keys.py")),
        (["src/auth/login.py"], yes("access"), ("high-risk", 'risk tier HIGH: access "its words"')),
    ],
)
def test_a_package_that_may_change_a_sensitive_path_starts_higher(repo, owned, answers, route):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), SENSITIVE)
    got = open_package.open_package(repo, {**REQUEST, "owned_paths": owned, "risk_answers": answers})
    assert (got["route"], got["reason"]) == route
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert choose_route.current(repo, pkg) == route


@pytest.mark.parametrize("check", ["git diff --name-only HEAD", "git log -1"])
def test_a_check_that_asks_git_is_refused_before_the_package_is_written(repo, check):
    """Checks run in a copy of the files without .git, so such a command can never pass."""
    with pytest.raises(open_package.Refuse) as refused:
        open_package.open_package(repo, {**REQUEST, "checks": [check]})
    assert check in str(refused.value)
    assert "without .git" in str(refused.value)
    assert not os.path.exists(os.path.join(repo, ".planning", "ledger", "T1.package.yaml"))


def _with_regression(cmd, **extra):
    row = {**REQUEST["contract"][0], "regression_test": cmd}
    return {**REQUEST, "contract": [row], **extra}


def test_contract_regression_test_passing_inline_refuses(repo):
    cmd = 'python3 -c "x = 1; assert x == 1"'
    with pytest.raises(open_package.Refuse) as err:
        open_package.open_package(repo, _with_regression(cmd))
    text = str(err.value)
    assert "C1" in text and cmd in text and "main" in text
    assert "it must fail before the fix: give a command that does, or leave regression_test out." in text
    assert not os.path.exists(os.path.join(repo, ".planning", "ledger", "T1.package.yaml"))


def test_contract_regression_test_passing_pytest_opens_with_note(repo):
    cmd = "python3 -m pytest --version"
    got = open_package.open_package(repo, _with_regression(cmd))
    assert any("C1" in note and "passes on base" in note and "must fail" in note for note in got["notes"])


def test_contract_regression_test_failing_opens_with_no_note(repo):
    cmd = 'python3 -c "assert False"'
    got = open_package.open_package(repo, _with_regression(cmd))
    assert not any("passes on base" in note for note in got["notes"])


def test_replaces_also_runs_contract_regression_test(repo):
    open_package.open_package(repo, _with_regression("true"))
    got = open_package.open_package(repo, {"replaces": "T1", "objective": "make it better"})
    assert any("C1" in note and "passes on base" in note for note in got["notes"])


def test_contract_regression_test_with_operator_outside_quotes_is_noted(repo):
    cmd = 'python3 -c "assert 1 == 1" && true'
    got = open_package.open_package(repo, _with_regression(cmd))
    assert any("passes on base" in note for note in got["notes"])
