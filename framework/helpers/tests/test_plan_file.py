"""plan_file.py: the form bm writes for a package, and what it reads back from it."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import HELPERS_DIR, make_repo, run_script, write

sys.path.insert(0, HELPERS_DIR)
import change_checks
import open_package
import package_file
import plan_file
import risk_answers

FILLED = {
    "Goal": "Add b, so that a: works #1.",
    "Risk answers": "\n".join(
        [f"- {q.name}: no" for q in risk_answers.QUESTIONS] + [f'- {name}: yes "add a"' for name in risk_answers.SIMPLE]
    ),
    "Files": "- src/a.py\n- `tests/`",
    "What must be true": "- a works: it returns 2\n  shown by: make test",
    "Checks": "- true",
}


@pytest.fixture
def repo(tmp_path):
    return make_repo(str(tmp_path))


def fill(repo, plan, **sections):
    """Write under each heading of the plan, as the model does. The rest of the file stays."""
    path = os.path.join(repo, plan["path"])
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    for heading, body in sections.items():
        head, rest = text.split(f"\n## {heading}\n", 1)
        after = rest.split("\n## ", 1)
        text = f"{head}\n## {heading}\n\n{body}\n" + (f"\n## {after[1]}" if len(after) > 1 else "")
    write(path, text)
    return plan["id"]


def new(repo, kind="task", replaces=None):
    return plan_file.new(repo, {"type": kind, "replaces": replaces})


def read(repo, pkg_id):
    return plan_file.read(repo, pkg_id)


def opened(repo, request):
    return open_package.open_package(repo, request)


def refused(repo, request):
    with pytest.raises((open_package.Refuse, package_file.PackageError)) as exc:
        opened(repo, request)
    return exc.value.problems


def test_a_filled_plan_opens_the_package_it_describes(repo):
    pkg_id = fill(repo, new(repo), **{**FILLED, "Specs": "- .planning/specs/s.md#Feature A"})
    assert opened(repo, read(repo, pkg_id))["id"] == pkg_id == "T1"
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert pkg["objective"] == FILLED["Goal"]
    assert pkg["owned_paths"] == ["src/a.py", "tests/"]
    assert pkg["contract"] == [{"id": "C1", "claim": "a works: it returns 2", "evidence": "make test"}]
    assert (pkg["checks"], pkg["specs"], pkg["risk"]) == (["true"], [".planning/specs/s.md#Feature A"], "LOW")


def test_a_repository_without_specs_is_not_asked_for_one(repo):
    os.remove(os.path.join(repo, ".planning", "specs", "s.md"))
    plan = new(repo)
    assert "## Specs" not in plan["text"]
    opened(repo, read(repo, fill(repo, plan, **FILLED)))
    assert package_file.load(package_file.find(repo, "T1"))["specs_none"] == "the repository has no specs"


def test_a_repository_with_specs_needs_a_section_or_a_reason(repo):
    pkg_id = fill(repo, new(repo), **FILLED)
    assert any("## Specs" in p for p in refused(repo, read(repo, pkg_id)))
    fill(repo, {"id": pkg_id, "path": f".planning/ledger/{pkg_id}.plan.md"}, Specs="none: only a typo")
    opened(repo, read(repo, pkg_id))
    assert package_file.load(package_file.find(repo, "T1"))["specs_none"] == "only a typo"


def test_an_untouched_plan_is_refused_with_everything_it_needs(repo):
    problems = "\n".join(refused(repo, read(repo, new(repo)["id"])))
    for heading in ("Goal", "Files", "What must be true", "Specs"):
        assert f"## {heading}" in problems
    for question in risk_answers.QUESTIONS:
        assert question.name in problems
    for field in ("objective", "owned_paths", "contract"):
        assert field not in problems, "the plan has headings, not fields"


@pytest.mark.parametrize(
    "heading, body, words",
    [
        ("Files", "- src/a.py (new)", "src/a.py (new)"),
        ("Files", "Everything under src.", "Everything under src."),
        ("Risk answers", "- clock: maybe", "clock: maybe"),
        ("What must be true", "a works", "a works"),
        ("What must be true", "- a works\n  proof: make test", "proof: make test"),
        ("What must be true", "- a works", "shown by"),
    ],
)
def test_a_line_that_cannot_be_read_is_refused_and_quoted(repo, heading, body, words):
    pkg_id = fill(repo, new(repo), **{**FILLED, "Specs": "none: x", heading: body})
    assert any(f"## {heading}" in p and words in p for p in refused(repo, read(repo, pkg_id)))


def test_a_heading_that_is_gone_or_unknown_is_refused(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x")
    path = os.path.join(repo, plan["path"])
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    write(path, text.replace("## Files", "## File list"))
    problems = "\n".join(refused(repo, read(repo, "T1")))
    assert "## Files" in problems and "## File list" in problems


def test_optional_headings_reach_the_package(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x")
    with open(os.path.join(repo, plan["path"]), "a", encoding="utf-8") as fh:
        fh.write("\n## Must not change\n\n- src/a_test.py\n\n## Tests that may change\n\n- tests/t.py\n\n## Route\n\nhigh-risk\n")
    assert opened(repo, read(repo, "T1"))["route"] == "high-risk"
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert (pkg["protected_paths"], pkg["tests_may_change"]) == (["src/a_test.py"], ["tests/t.py"])


def test_a_path_alone_on_its_line_needs_no_dash(repo):
    plan = new(repo)
    got = read(repo, fill(repo, plan, **{**FILLED, "Files": "- src/a.py\ntests/t.py"}))
    assert (got["owned_paths"], got["from_plan"]) == (["src/a.py", "tests/t.py"], [])


def test_the_form_says_which_added_headings_hold_only_paths(repo):
    intro = new(repo)["text"].split("\n## Goal\n")[0]
    assert "`## Must not change`, `## Tests that may change`: one path per line, nothing else" in intro


def test_a_bug_fix_and_a_wrapped_claim(repo):
    body = "- a works,\n  also for zero\n  shown by: make test\n  fails today: `exit 1`"
    fill(repo, new(repo), **{**FILLED, "What must be true": body, "Specs": "none: x"})
    row = read(repo, "T1")["contract"][0]
    assert row == {"claim": "a works, also for zero", "evidence": "make test", "regression_test": "exit 1"}


def test_a_refactor_has_its_own_heading(repo):
    plan = new(repo, "refactor")
    assert "## Refactor" in plan["text"] and "## Refactor" not in new(repo)["text"]
    body = "gets better: lines\nmeasured by: echo 3\nsame output: echo x\nsame output: echo y"
    fill(repo, plan, **FILLED, Specs="none: x", Refactor=body)
    assert read(repo, "T1")["refactor"] == {"metric": "lines", "measure": "echo 3", "golden": ["echo x", "echo y"]}


def full_package(repo):
    request = {
        "objective": "do: the 'thing'\nin two lines", "risk_answers": {q.name: {"answer": "no"} for q in risk_answers.QUESTIONS}
        | {name: {"answer": "yes", "quote": "add a"} for name in risk_answers.SIMPLE},
        "owned_paths": ["src/a.py"], "checks": ["test -d ."], "specs_none": "none", "protected_paths": ["src/b.py"],
        "contract": [{"claim": "a works", "evidence": "make test"}, {"claim": "b too", "evidence": "x", "regression_test": "exit 1"}],
        "refactor": {"metric": "lines", "measure": "echo 3", "golden": ["echo x"]},
    }
    opened(repo, request)
    return package_file.load(package_file.find(repo, "T1"))


def test_a_correction_shows_the_old_plan_and_passes_on_only_what_changed(repo):
    old = full_package(repo)
    plan = new(repo, "correction", "T1")
    assert "- C2: b too" in plan["text"]
    assert read(repo, "T2") == {"id": "T2", "replaces": "T1", "from_plan": []}
    fill(repo, plan, Files="- src/a.py\n- src/c.py")
    got = opened(repo, read(repo, "T2"))
    assert (got["replaces"], got["changed"]) == ("T1", ["owned_paths"])
    pkg = package_file.load(package_file.find(repo, "T2"))
    same = ("objective", "contract", "checks", "protected_paths", "refactor", "specs_none", "risk")
    assert [pkg[k] for k in same] == [old[k] for k in same]


@pytest.mark.parametrize("kind, replaces", [("correction", None), ("correction", "T9"), ("task", "T1"), ("fix", None)])
def test_a_plan_that_cannot_be_started_leaves_no_file(repo, kind, replaces):
    res = run_script("plan_file.py", "new", repo, json.dumps({"type": kind, "replaces": replaces}))
    assert res.returncode == 2 and res.stderr.startswith("plan_file: ")
    assert not os.path.exists(os.path.join(repo, ".planning", "ledger", "T1.plan.md"))


def test_two_plans_get_two_ids(repo):
    assert [new(repo)["id"], new(repo)["id"]] == ["T1", "T2"]


def test_the_plan_names_the_commands_that_run_anyway(repo):
    write(os.path.join(repo, change_checks.LIST_RELATIVE), 'commands: ["make test"]\nchecks: []\n')
    plan = new(repo)
    assert "make test" in plan["text"]
    fill(repo, plan, **{**FILLED, "Checks": ""}, Specs="none: x")
    assert read(repo, "T1")["checks"] == []


def test_a_refusal_of_the_plan_is_told_apart_from_one_of_the_repository(repo):
    pkg_id = new(repo)["id"]
    res = run_script("open_package.py", repo, json.dumps(read(repo, pkg_id)))
    assert res.returncode == 3
    fill(repo, {"id": pkg_id, "path": f".planning/ledger/{pkg_id}.plan.md"}, **{**FILLED, "Checks": "- no-such-command-x"}, Specs="none: x")
    assert run_script("open_package.py", repo, json.dumps(read(repo, pkg_id))).returncode == 2
