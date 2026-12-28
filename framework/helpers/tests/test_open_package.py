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
import check_baseline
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


def test_a_fix_answers_the_findings_where_the_handoff_check_looks_for_it():
    pkg = {"id": "T1", "objective": "o", "branch": "b", "contract": [{"id": "C1", "claim": "a"}], "specs": ["s.md#A"]}
    shown = {"C1": "seen", "s.md#A": "done", "fixed": "the limit is 10 now"}
    own_work.check_shown(pkg, shown)
    assert "## Addressed findings\n\nthe limit is 10 now\n" in own_work.report_text(pkg, shown, "abc", ["a"])
    del shown["fixed"]
    assert "Addressed findings" not in own_work.report_text(pkg, shown, "abc", ["a"])


@pytest.mark.parametrize(
    "extra, message",
    [
        ({}, "feat(T1): do the thing"),
        ({"contract": [{"id": "C1", "regression_test": "pytest"}]}, "fix(T1): do the thing"),
        ({"refactor": {"metric": "lines"}}, "refactor(T1): do the thing"),
    ],
)
def test_the_commit_message_follows_conventional_commits(extra, message):
    pkg = {"id": "T1", "objective": "do\n  the thing", "contract": [{"id": "C1"}], **extra}
    assert own_work.commit_message(pkg) == message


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


def refactor_of(repo, **fields):
    open_package.open_package(repo, {**REQUEST, "refactor": {"metric": "m", "measure": "echo 1", **fields}})
    return package_file.load(package_file.find(repo, "T1"))["refactor"]


def test_a_command_that_is_a_check_is_not_compared_by_its_output(repo):
    assert refactor_of(repo, golden=["true", "echo hi"])["golden"] == ["echo hi"]


def test_a_repository_command_is_not_compared_by_its_output_either(repo):
    set_commands(repo, ["test -d ."])
    assert refactor_of(repo, golden=["test -d ."])["golden"] == []


@pytest.mark.parametrize("cmd", [
    "python3 -m pytest -q", "pytest", "cd app && uv run pytest agent_tests/ -q", ".venv/bin/pytest -q | tail -1",
    "python -m unittest discover", "npm test", "npm run test:unit", "node --experimental-x --test a.mjs",
    "go test ./...", "cargo test", "make test",
])
def test_a_golden_that_runs_tests_becomes_a_check(cmd):
    refactor, checks = open_package.tests_are_checks({"golden": [cmd, "echo hi"]}, ["true"])
    moved = f"set -o pipefail; {cmd}" if "|" in cmd else cmd
    assert (refactor["golden"], checks) == (["echo hi"], ["true", moved])


@pytest.mark.parametrize("also_a_check", [False, True])
def test_a_piped_test_command_still_fails_when_a_test_fails(repo, also_a_check):
    cmd = "python3 -m unittest no_such_test 2>&1 | tail -1"
    checks = ["true", cmd] if also_a_check else ["true"]
    _, checks = open_package.tests_are_checks({"golden": [cmd]}, checks)
    assert any(check_baseline.run_in(check, repo)[0] != 0 for check in checks)


@pytest.mark.parametrize("cmd", [
    "cat tests/out.txt", "python3 tools/show.py --test-data x", "python3 -c 'from a import f; print(f(1))'", "make report",
])
def test_a_golden_that_only_mentions_tests_is_still_compared(cmd):
    refactor, checks = open_package.tests_are_checks({"golden": [cmd]}, ["true"])
    assert (refactor["golden"], checks) == ([cmd], ["true"])


def test_a_refactor_can_leave_golden_out(repo):
    assert "golden" not in refactor_of(repo)


def test_a_malformed_golden_is_still_refused(repo):
    with pytest.raises(open_package.Refuse, match="golden must be a list"):
        refactor_of(repo, golden="true")


def readback_result(repo, old_id, outcome):
    report = os.path.join(repo, "readback-report.md")
    write(report + ".result.json", json.dumps({"kind": "result", "outcome": outcome}))
    write(
        os.path.join(repo, ".planning", "ledger", f"{old_id}.lanes.json"),
        json.dumps({"readback": {"report": report}}),
    )


def ledger(repo, pkg_id):
    path = os.path.join(repo, ".planning", "ledger", f"{pkg_id}.md")
    return open(path, encoding="utf-8").read() if os.path.exists(path) else None


@pytest.mark.parametrize(
    "setup, wanted",
    [
        (lambda repo: readback_result(repo, "T1", "mismatch"), True),
        (lambda repo: readback_result(repo, "T1", "match"), False),
        (lambda repo: None, False),
    ],
)
def test_a_corrected_package_records_the_readback_only_after_a_mismatch(repo, setup, wanted):
    open_package.open_package(repo, REQUEST)
    setup(repo)
    open_package.open_package(repo, {"replaces": "T1", "objective": "y"})
    text = ledger(repo, "T2")
    if not wanted:
        assert text is None
        return
    assert text == "# T2\n\n## Plan checked\n\nresult: corrected\nafter: T1\n"


def test_a_mismatch_lanes_entry_without_a_result_does_nothing(repo):
    open_package.open_package(repo, REQUEST)
    write(
        os.path.join(repo, ".planning", "ledger", "T1.lanes.json"),
        json.dumps({"readback": {"report": os.path.join(repo, "missing-report.md")}}),
    )
    open_package.open_package(repo, {"replaces": "T1", "objective": "y"})
    assert ledger(repo, "T2") is None


def test_a_replacement_of_a_corrected_package_is_corrected_too(repo):
    open_package.open_package(repo, REQUEST)
    write(os.path.join(repo, ".planning", "ledger", "T1.md"),
          "# T1\n\n## Plan checked\n\nresult: corrected\nafter: T0\n")
    open_package.open_package(repo, {"replaces": "T1", "objective": "y"})
    assert "result: corrected\nafter: T1" in ledger(repo, "T2")
    open_package.open_package(repo, {"replaces": "T2", "objective": "z"})
    assert "result: corrected\nafter: T2" in ledger(repo, "T3")


def test_an_earlier_corrected_section_does_not_count_after_a_later_match(repo):
    open_package.open_package(repo, REQUEST)
    write(os.path.join(repo, ".planning", "ledger", "T1.md"),
          "# T1\n\n## Plan checked\n\nresult: corrected\nafter: T0\n\n## Plan checked\n\nresult: match\n")
    open_package.open_package(repo, {"replaces": "T1", "objective": "y"})
    assert ledger(repo, "T2") is None


def test_recording_corrected_appends_to_an_existing_ledger(repo):
    old_ledger = "# T2\n\n## READY\n\nopened before\n"
    write(os.path.join(repo, ".planning", "ledger", "T2.md"), old_ledger)
    open_package.record_corrected(repo, "T2", "T1")
    assert ledger(repo, "T2") == old_ledger + "\n## Plan checked\n\nresult: corrected\nafter: T1\n"


def test_a_readback_report_path_relative_to_the_repository_counts(repo):
    open_package.open_package(repo, REQUEST)
    report = os.path.join(repo, "readback-report.md")
    write(report + ".result.json", json.dumps({"kind": "result", "outcome": "mismatch"}))
    write(
        os.path.join(repo, ".planning", "ledger", "T1.lanes.json"),
        json.dumps({"readback": {"report": "readback-report.md"}}),
    )
    open_package.open_package(repo, {"replaces": "T1", "objective": "y"})
    assert "## Plan checked\n\nresult: corrected\nafter: T1\n" in ledger(repo, "T2")
