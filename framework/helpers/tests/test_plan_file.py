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


def test_a_heading_that_is_gone_is_refused(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x")
    path = os.path.join(repo, plan["path"])
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    write(path, text.replace("## Files", "## File list"))
    assert any("## Files" in p for p in refused(repo, read(repo, "T1")))


def test_optional_headings_reach_the_package(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x")
    write(os.path.join(repo, "src/a_test.py"), "")
    with open(os.path.join(repo, plan["path"]), "a", encoding="utf-8") as fh:
        fh.write("\n## Must not change\n\n- src/a_test.py\n\n## Tests that may change\n\n- tests/t.py\n\n## Route\n\nhigh-risk\n")
    assert opened(repo, read(repo, "T1"))["route"] == "high-risk"
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert (pkg["protected_paths"], pkg["tests_may_change"]) == (["src/a_test.py"], ["tests/t.py"])


def test_a_path_alone_on_its_line_needs_no_dash(repo):
    plan = new(repo)
    got = read(repo, fill(repo, plan, **{**FILLED, "Files": "- src/a.py\ntests/t.py"}))
    assert (got["owned_paths"], got["from_plan"]) == (["src/a.py", "tests/t.py"], [])


def test_the_form_shows_the_guide_and_names_its_page(repo):
    text = new(repo)["text"]
    assert ".planning/orch/skills/deliver-task/templates/plan-guide.md" in text.split("\n## Goal\n")[0]
    told = plan_file.guide()
    assert set(told) == set(plan_file.HEADINGS)
    assert [heading for heading, said in told.items() if "Example:" not in said] == []
    for heading in ("Goal", "Files", "What must be true", "Design", "Checks"):
        assert told[heading].splitlines()[0] in text.split(f"\n## {heading}\n")[1].split("\n## ")[0]


def test_the_filled_plan_of_the_guide_opens_a_package(repo):
    os.remove(os.path.join(repo, ".planning", "specs", "s.md"))
    plan = new(repo)
    page = plan_file.load(os.path.join(HELPERS_DIR, "..", plan_file.GUIDE))
    filled = page.split("```markdown\n")[1].split("```")[0]
    write(os.path.join(repo, plan["path"]), filled.replace("- python -m pytest -q", "- true"))
    got = read(repo, "T1")
    assert got["from_plan"] == []
    opened(repo, got)
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert pkg["design"].startswith("`count_lines` returns 0") and len(pkg["contract"]) == 3


def test_explain_repeats_what_the_guide_says_of_a_section(repo):
    res = run_script("plan_file.py", "explain", repo, "Checks", "Not a heading", "Route")
    assert res.stdout.startswith("## Checks\n") and "\n## Route\n" in res.stdout and "Not a heading" not in res.stdout


@pytest.mark.parametrize(
    "said, quote",
    [
        ('yes "add a" and the rules per status.', "add a"),
        ('yes. "add a", with an exact rule for each case', "add a"),
        ('yes \u2014 \u201cadd a\u201d (from the task)', "add a"),
        ('yes "If it had changed, it is "after"."', 'If it had changed, it is "after".'),
        ("yes add a", "add a"),
    ],
)
def test_only_the_words_inside_the_quotes_are_the_quote(repo, said, quote):
    body = FILLED["Risk answers"].replace('exact_result: yes "add a"', f"exact_result: {said}")
    assert read(repo, fill(repo, new(repo), **{**FILLED, "Risk answers": body}))["risk_answers"]["exact_result"]["quote"] == quote


@pytest.mark.parametrize("said", ["high", "High risk", "`high-risk`", "high-risk."])
def test_a_route_in_other_words_is_the_same_route(repo, said):
    plan = new(repo)
    fill(repo, plan, **FILLED)
    with open(os.path.join(repo, plan["path"]), "a", encoding="utf-8") as fh:
        fh.write(f"\n## Route\n\n{said}\n")
    assert read(repo, "T1")["route"] == "high-risk"


def test_a_route_that_is_none_is_refused_under_its_heading(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x")
    with open(os.path.join(repo, plan["path"]), "a", encoding="utf-8") as fh:
        fh.write("\n## Route\n\nas usual\n")
    assert any(p.startswith("## Route: ") and "as usual" in p for p in refused(repo, read(repo, "T1")))


def test_a_check_needs_no_dash_and_a_claim_can_name_its_own_command(repo):
    body = {**FILLED, "Checks": "make test\n- true", "What must be true": "- The suite passes: `make test`"}
    got = read(repo, fill(repo, new(repo), **body))
    assert (got["checks"], got["from_plan"]) == (["make test", "true"], [])
    assert got["contract"] == [{"claim": "The suite passes: `make test`", "evidence": "make test"}]


def test_a_changed_first_line_does_not_change_what_was_asked(repo):
    full_package(repo)
    plan = new(repo, "correction", "T1")
    write(os.path.join(repo, plan["path"]), plan["text"].replace("# T2: correction of T1", "# Make a work"))
    assert read(repo, "T2") == {"id": "T2", "replaces": "T1", "from_plan": [], "told": []}


def test_design_notes_reach_the_package_as_they_were_written(repo):
    notes = "Order:\n\n1. pay\n   - then write it down\n2. send\n\n| a | b |"
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x", Design=notes)
    path = os.path.join(repo, plan["path"])
    text = plan_file.load(path)
    write(path, text.replace("## Design\n", "## Design (settled; the worker follows it)\n"))
    opened(repo, read(repo, "T1"))
    assert package_file.load(package_file.find(repo, "T1"))["design"] == notes


def test_the_form_asks_for_shared_parts_right_after_the_design(repo):
    text = new(repo)["text"]
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings[headings.index("## Design") + 1] == "## Shared parts"


def test_shared_parts_reach_the_worker_with_the_design(repo):
    pkg_id = fill(repo, new(repo), **{**FILLED, "Specs": "none: t", "Design": "Write, then rename.", "Shared parts": "- the file\n  used by: a, b"})
    request = read(repo, pkg_id)
    assert request["design"] == "Write, then rename.\n\n### Shared parts\n\n- the file\n  used by: a, b"
    assert "shared_parts" not in request


def test_an_empty_shared_parts_section_adds_nothing(repo):
    pkg_id = fill(repo, new(repo), **{**FILLED, "Specs": "none: t", "Design": "Write, then rename."})
    assert read(repo, pkg_id)["design"] == "Write, then rename."


def test_notes_and_a_heading_of_ones_own_are_kept_and_never_refused(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x", Notes="- shown by whom?\n\nroute: high")
    path = os.path.join(repo, plan["path"])
    write(path, plan_file.load(path) + "\n## Order of work\n\nfirst a, then b\n")
    got = opened(repo, read(repo, "T1"))
    assert any("## Order of work" in note for note in got["notes"])
    pkg = package_file.load(package_file.find(repo, "T1"))
    assert pkg["notes"] == "- shown by whom?\n\nroute: high\n\n### Order of work\n\nfirst a, then b"
    assert (got["route"], "plan" in pkg) == ("low-risk", False)


def test_a_plan_without_a_design_heading_is_fine(repo):
    plan = new(repo)
    fill(repo, plan, **FILLED, Specs="none: x")
    path = os.path.join(repo, plan["path"])
    write(path, plan_file.load(path).replace("## Design\n", ""))
    assert "design" not in read(repo, "T1")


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


def full_package(repo, **more):
    request = {
        "objective": "do: the 'thing'\nin two lines", "risk_answers": {q.name: {"answer": "no"} for q in risk_answers.QUESTIONS}
        | {name: {"answer": "yes", "quote": "add a"} for name in risk_answers.SIMPLE},
        "owned_paths": ["src/a.py"], "checks": ["test -d ."], "specs_none": "none", "protected_paths": ["src/b.py"],
        "contract": [{"claim": "a works", "evidence": "make test"}, {"claim": "b too", "evidence": "x", "regression_test": "exit 1"}],
        "refactor": {"metric": "lines", "measure": "echo 3", "golden": ["echo x"]},
        **more,
    }
    opened(repo, request)
    return package_file.load(package_file.find(repo, "T1"))


def test_a_correction_shows_the_old_plan_and_passes_on_only_what_changed(repo):
    old = full_package(repo)
    plan = new(repo, "correction", "T1")
    assert "- C2: b too" in plan["text"]
    assert read(repo, "T2") == {"id": "T2", "replaces": "T1", "from_plan": [], "told": []}
    fill(repo, plan, Files="- src/a.py\n- src/c.py")
    got = opened(repo, read(repo, "T2"))
    assert (got["replaces"], got["changed"]) == ("T1", ["owned_paths"])
    pkg = package_file.load(package_file.find(repo, "T2"))
    same = ("objective", "contract", "checks", "protected_paths", "refactor", "specs_none", "risk")
    assert [pkg[k] for k in same] == [old[k] for k in same]


def test_a_correction_shows_the_old_design_and_can_drop_it(repo):
    old = full_package(repo, design="one\n\ntwo")
    plan = new(repo, "correction", "T1")
    assert "one\n\ntwo" in plan["text"] and old["design"] == "one\n\ntwo"
    assert "design" not in read(repo, "T2")
    fill(repo, plan, Design="one")
    assert read(repo, "T2")["design"] == "one"
    fill(repo, plan, Design="")
    opened(repo, read(repo, "T2"))
    assert "design" not in package_file.load(package_file.find(repo, "T2"))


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


def ready(repo, kind="task", more="", **sections):
    """The path of a filled plan with `more` written at its end."""
    plan = new(repo, kind)
    fill(repo, plan, **{**FILLED, "Specs": "none: x", **sections})
    path = os.path.join(repo, plan["path"])
    write(path, plan_file.load(path) + more)
    return path


def test_a_heading_in_a_code_block_is_an_example(repo):
    design = "Write this:\n\n```markdown\n<!-- keep -->\n## Checks\n\n- rm -r build\n```\n\nand no more."
    ready(repo, Design=design)
    got = read(repo, "T1")
    assert (got["design"], got["checks"], got["from_plan"], got["told"]) == (design, ["true"], [], [])


def test_a_code_block_in_a_code_block_is_an_example(repo):
    design = "````markdown\n## Must not change\n```sh\nls\n```\n- src/a.py\n````"
    ready(repo, Design=design)
    got = read(repo, "T1")
    assert (got["design"], "protected_paths" in got, got["from_plan"]) == (design, False, [])


def test_a_forgotten_end_of_a_code_block_hides_no_heading(repo):
    ready(repo, Design="```sh\nls", more="\n## Route\n\nhigh\n\n```sh\nls\n```\n")
    assert any("inside another" in p for p in refused(repo, read(repo, "T1")))


@pytest.mark.parametrize("own", ["Routes", "Error levels", "Health check endpoint", "Command line parsing", "Protected routes", "Frozen dataclasses", "What does not change", "Why the schema does not change"])
def test_an_ordinary_heading_in_the_design_is_fine(repo, own):
    ready(repo, Design=f"one\n\n## {own}\n\ntwo")
    got = read(repo, "T1")
    assert (got["design"], got["from_plan"]) == (f"one\n\n### {own}\n\ntwo", [])


def test_a_second_line_of_a_kind_is_kept_or_refused(repo):
    ready(repo, **{"What must be true": "- a works\n  shown by: x\n  shown by: y"})
    assert read(repo, "T1")["contract"] == [{"claim": "a works", "evidence": "x; y"}]
    fill(repo, {"id": "T1", "path": ".planning/ledger/T1.plan.md"}, **{"What must be true": "- a\n  shown by: x\n  fails today: a\n  fails today: b"})
    assert any("one `fails today`" in p for p in read(repo, "T1")["from_plan"])


def test_a_code_block_that_is_never_closed_is_refused(repo):
    ready(repo, Design="```sh\nmake")
    assert any("never closed" in p for p in refused(repo, read(repo, "T1")))


def test_a_heading_inside_the_design_stays_in_it(repo):
    ready(repo, Design="one\n\n## Order\n\ntwo")
    got = read(repo, "T1")
    assert (got["design"], "notes" in got) == ("one\n\n### Order\n\ntwo", False)


def test_only_a_comment_that_stands_alone_is_taken_out(repo):
    ready(repo, Checks="- grep -q '<!-- x -->' src/a.py", Design="Print `<!-- made by bm -->` first.\n<!-- a --> kept\n<!-- b -->")
    got = read(repo, "T1")
    assert got["checks"] == ["grep -q '<!-- x -->' src/a.py"]
    assert got["design"] == "Print `<!-- made by bm -->` first.\n<!-- a --> kept"


@pytest.mark.parametrize("second", ["- {0}: yes \"add a\"\n- {0}: no", "- {0}: no, but yes for old files"])
def test_two_answers_to_one_question_are_refused(repo, second):
    name = risk_answers.QUESTIONS[0].name
    others = "\n".join(line for line in FILLED["Risk answers"].splitlines() if not line.startswith(f"- {name}:"))
    ready(repo, **{"Risk answers": f"{others}\n{second.format(name)}"})
    assert any("one answer" in p for p in refused(repo, read(repo, "T1")))


def test_a_heading_that_stands_there_twice_is_refused(repo):
    ready(repo, more="\n## Checks\n\n- false\n")
    assert any("twice" in p for p in refused(repo, read(repo, "T1")))


def test_a_refactor_without_its_measure_is_refused(repo):
    ready(repo, "refactor")
    assert any("## Refactor is empty" in p for p in refused(repo, read(repo, "T1")))


@pytest.mark.parametrize("own, real", [
    ("Protected files", "Must not change"), ("Do not touch", "Must not change"), ("Risk", "Route"),
    ("Test commands", "Checks"), ("Tests to change", "Tests that may change"), ("Must not be changed", "Must not change"),
    ("Files not to be modified", "Must not change"), ("Do not alter", "Must not change"), ("Frozen files", "Must not change"),
    ("Off limit", "Must not change"), ("What must not change", "Must not change"), ("Files to keep unchanged", "Must not change"),
    ("Leave unchanged", "Must not change"), ("Extra checks", "Checks"),
])
def test_a_heading_bm_might_act_on_is_no_note(repo, own, real):
    ready(repo, more=f"\n## {own}\n\n- src/a.py\n")
    assert any(f"`## {real}`" in p for p in refused(repo, read(repo, "T1")))


@pytest.mark.parametrize("key", ["  Fails today: ", "  - fails today: ", "- fails today: ", "- `fails today: "])
def test_a_key_line_is_known_in_any_dress(repo, key):
    end = "`" if "`" in key else ""
    ready(repo, **{"What must be true": f"- a works\n  - Shown by: make test\n{key}exit 1{end}"})
    assert read(repo, "T1")["contract"] == [{"claim": "a works", "evidence": "make test", "regression_test": "exit 1"}]


def test_what_is_clear_is_not_refused(repo):
    answers = FILLED["Risk answers"].replace(": no", ": No")
    ready(repo, more="\n## Route\n\n- high-risk\n", **{
        "Risk answers": answers, "What must be true": "1. a works\n   shown by: x\n2. b too\n   shown by: y",
        "Specs": "None: a typo", "Checks": "```sh\ntrue\n```\nnone"})
    got = read(repo, "T1")
    assert ([row["claim"] for row in got["contract"]], got["specs_none"]) == (["a works", "b too"], "a typo")
    assert (got["checks"], got["route"], got["from_plan"]) == (["true"], "high-risk", [])


def test_a_path_that_is_not_there_protects_nothing(repo):
    ready(repo, more="\n## Must not change\n\n- src/a.py:12\n- docs/*.md\n")
    problems = refused(repo, read(repo, "T1"))
    assert any("`src/a.py:12`" in p for p in problems) and not any("docs/" in p for p in problems)


def test_a_correction_can_take_out_what_the_old_plan_had(repo):
    full_package(repo, skills=["code-factory"], route="high-risk")
    fill(repo, new(repo, "correction", "T1"), Refactor="", Route="", Skills="")
    opened(repo, read(repo, "T2"))
    pkg = package_file.load(package_file.find(repo, "T2"))
    assert not {"refactor", "route", "skills"} & set(pkg)


def test_a_correction_leaves_the_words_of_the_other_entries_alone(repo):
    rows = [{"claim": "prints  two\nlines", "evidence": "x"}, {"claim": "b", "evidence": "y"}]
    full_package(repo, contract=rows, design="see\n\n```\n## Files\n```\n\n## Order\n\na")
    plan = new(repo, "correction", "T1")
    assert read(repo, "T2") == {"id": "T2", "replaces": "T1", "from_plan": [], "told": []}
    path = os.path.join(repo, plan["path"])
    write(path, plan_file.load(path).replace("shown by: y", "shown by: z"))
    assert [(r["claim"], r["evidence"]) for r in read(repo, "T2")["contract"]] == [("prints  two\nlines", "x"), ("b", "z")]
