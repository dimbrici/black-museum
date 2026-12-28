import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import package_file
from pkgtest import BASE_PKG, git, make_repo, run_script, write


@pytest.fixture(autouse=True)
def outside_a_repo(tmp_path, monkeypatch):
    """The command checks base against the repo it runs in, so do not run it in this one."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def repo(tmp_path):
    return str(tmp_path / "repo")


def path(repo, pkg_id="T1", text=None):
    p = os.path.join(repo, ".planning", "ledger", f"{pkg_id}.package.yaml")
    write(p, BASE_PKG.format(id=pkg_id, report="/tmp/r.md") if text is None else text)
    return p


def problems(repo, text, pkg_id="T1"):
    with pytest.raises(package_file.PackageError) as ctx:
        package_file.load(path(repo, pkg_id, text))
    return ctx.value.problems


def spec_text(line):
    base = BASE_PKG.format(id="T1", report="/r")
    return re.sub(r"^specs:.*$", line, base, flags=re.MULTILINE)


def test_valid_loads(repo):
    pkg = package_file.load(path(repo))
    assert pkg["id"] == "T1"
    assert pkg["branch"] == "pkg/T1"


def test_each_required_field_missing(repo):
    required = ["id", "objective", "risk", "base", "branch", "owned_paths", "checks", "report"]
    for field in required:
        lines = BASE_PKG.format(id="T1", report="/tmp/r.md")
        kept = [l for l in lines.splitlines() if not l.startswith(field + ":")]
        probs = problems(repo, "\n".join(kept) + "\n")
        assert any(field in p for p in probs), (field, probs)


def without_contract(extra=""):
    lines = BASE_PKG.format(id="T1", report="/tmp/r.md").splitlines()
    kept = [l for l in lines if not l.startswith("contract:") and not l.startswith("  - {")]
    return "\n".join(kept) + "\n" + extra


def test_low_risk_work_needs_no_contract(repo):
    pkg = package_file.load(path(repo, text=without_contract()))
    assert pkg["contract"] == []
    assert package_file.claim_ids(pkg) == ["request"]


@pytest.mark.parametrize("change", [
    lambda t: t.replace("risk: LOW", "risk: MEDIUM"),
    lambda t: t + "route: medium-risk\n",
    lambda t: t + "plan: .planning/plans/p.md\n",
])
def test_work_above_low_risk_needs_a_contract(repo, change):
    assert any(p.startswith("missing required field: contract") for p in problems(repo, change(without_contract())))


def test_work_above_low_risk_may_say_that_no_choice_is_open(repo):
    text = without_contract("contract: []\n").replace("risk: LOW", "risk: MEDIUM")
    assert package_file.load(path(repo, text=text))["contract"] == []


def test_the_shape_is_text(repo):
    assert package_file.load(path(repo, text=without_contract("shape: add() takes a list\n")))["shape"] == "add() takes a list"
    assert "shape must be a non-empty string" in problems(repo, without_contract("shape: [a]\n"))


def test_on_failure_is_one_line(repo):
    assert package_file.load(path(repo, text=without_contract("on_failure: keep the old file\n")))["on_failure"] == "keep the old file"
    assert "on_failure must be one line" in problems(repo, without_contract('on_failure: "a\\nb"\n'))


def test_bad_risk(repo):
    text = BASE_PKG.format(id="T1", report="/r").replace("risk: LOW", "risk: SEVERE")
    assert any("risk" in p for p in problems(repo, text))


def test_unknown_key(repo):
    text = BASE_PKG.format(id="T1", report="/r") + "ownd_paths: [x]\n"
    assert any("ownd_paths" in p for p in problems(repo, text))


def test_id_must_match_file_name(repo):
    text = BASE_PKG.format(id="T2", report="/r")
    assert any("file name" in p for p in problems(repo, text, "T1"))


def test_bad_id_pattern(repo):
    text = BASE_PKG.format(id="1bad", report="/r")
    assert any("id" in p for p in problems(repo, text, "1bad"))


def test_branch_equals_base(repo):
    text = BASE_PKG.format(id="T1", report="/r").replace("branch: pkg/T1", "branch: main")
    assert any("branch" in p for p in problems(repo, text))


def test_contract_duplicate_and_bad_ids(repo):
    text = BASE_PKG.format(id="T1", report="/r").replace(
        '  - {id: C1, claim: "a works", evidence: "make test"}',
        '  - {id: C1, claim: "a", evidence: "e"}\n  - {id: C1, claim: "b", evidence: "e"}\n  - {id: bad, claim: "c", evidence: "e"}',
    )
    probs = problems(repo, text)
    assert any("duplicate" in p for p in probs)
    assert any("bad" in p for p in probs)


def test_empty_lists_rejected(repo):
    text = BASE_PKG.format(id="T1", report="/r")
    owned = re.sub(r"^owned_paths:.*$", "owned_paths: []", text, flags=re.MULTILINE)
    assert any("owned_paths" in p for p in problems(repo, owned))


def test_checks_may_be_empty_but_not_missing(repo):
    text = BASE_PKG.format(id="T1", report="/r")
    assert package_file.load(path(repo, text=text.replace('checks: ["true"]', "checks: []")))["checks"] == []
    assert problems(repo, text.replace('checks: ["true"]\n', "")) == ["missing required field: checks"]


def test_all_problems_listed_at_once(repo):
    probs = problems(repo, "id: T1\nrisk: NOPE\nzzz: 1\n")
    assert len(probs) >= 4


def test_not_a_mapping_and_bad_yaml(repo):
    assert problems(repo, "- a\n- b\n")
    assert problems(repo, "id: [unclosed\n")


def test_optional_fields(repo):
    text = BASE_PKG.format(id="T1", report="/r") + "worktree: ../wt/T1\nexecutor: t1-exec\nskills: [code-factory]\nroute: high-risk\nplan: .planning/plans/p.md\nprotected_paths: [src/x.py]\n"
    pkg = package_file.load(path(repo, text=text))
    assert pkg["worktree"] == "../wt/T1"
    assert pkg["route"] == "high-risk"
    assert pkg["plan"] == ".planning/plans/p.md"


def test_route_enum(repo):
    assert package_file.ROUTES == ("low-risk", "medium-risk", "high-risk")
    base = BASE_PKG.format(id="T1", report="/r")
    for route in package_file.ROUTES:
        assert package_file.load(path(repo, text=base + f"route: {route}\n"))["route"] == route
    probs = problems(repo, base + "route: full\n")
    assert "route must be one of low-risk|medium-risk|high-risk, got 'full'" in probs


def test_plan_must_be_non_empty_string(repo):
    base = BASE_PKG.format(id="T1", report="/r")
    for bad in ('""', "5"):
        assert any("plan" in p for p in problems(repo, base + f"plan: {bad}\n"))


def test_bad_optional_types(repo):
    text = BASE_PKG.format(id="T1", report="/r") + "skills: code-factory\nworktree: 5\n"
    probs = problems(repo, text)
    assert any("skills" in p for p in probs)
    assert any("worktree" in p for p in probs)


def test_tests_may_change_and_regression_test(repo):
    base = BASE_PKG.format(id="T1", report="/r")
    text = base.replace('evidence: "make test"}', 'evidence: "make test", regression_test: "make t"}')
    pkg = package_file.load(path(repo, text=text + "tests_may_change: [\"tests/old/**\"]\n"))
    assert pkg["tests_may_change"] == ["tests/old/**"]
    assert pkg["contract"][0]["regression_test"] == "make t"


def test_bad_tests_may_change_and_regression_test(repo):
    base = BASE_PKG.format(id="T1", report="/r")
    probs = problems(repo, base + "tests_may_change: tests/\n")
    assert any("tests_may_change" in p for p in probs)
    text = base.replace('evidence: "make test"}', 'evidence: "x", regression_test: 5}')
    probs = problems(repo, text)
    assert any("regression_test" in p for p in probs)


def test_specs_valid_and_refs(repo):
    pkg = package_file.load(path(repo, text=spec_text('specs: ["a/b.md#Login lockout", "c.md"]')))
    assert package_file.spec_refs(pkg) == [("a/b.md", "Login lockout"), ("c.md", None)]


def test_heading_may_contain_hash(repo):
    pkg = package_file.load(path(repo, text=spec_text('specs: ["a.md#C# notes"]')))
    assert package_file.spec_refs(pkg) == [("a.md", "C# notes")]


def test_specs_none(repo):
    pkg = package_file.load(path(repo, text=spec_text('specs_none: "tooling only"')))
    assert package_file.spec_refs(pkg) == []


def test_specs_both_or_neither(repo):
    both = spec_text('specs: ["a.md"]\nspecs_none: "x"')
    neither = spec_text("")
    for text in (both, neither):
        probs = problems(repo, text)
        assert any("specs_none" in p and "specs" in p for p in probs), probs


@pytest.mark.parametrize("ref", ["/abs/s.md", "../s.md", "a/../s.md", "a/s.txt", "a.md#", "a.md#  ", "#Head", ""])
def test_specs_bad_refs(repo, ref):
    probs = problems(repo, spec_text(f'specs: ["{ref}"]'))
    assert any("specs" in p for p in probs), (ref, probs)


@pytest.mark.parametrize("line", ["specs: []", 'specs: "a.md"', "specs: [5]", 'specs_none: ""', "specs_none: [x]"])
def test_specs_bad_shapes(repo, line):
    probs = problems(repo, spec_text(line))
    assert any("specs" in p for p in probs), (line, probs)


def test_find(repo):
    p = path(repo)
    assert package_file.find(repo, "T1") == p
    with pytest.raises(package_file.PackageError):
        package_file.find(repo, "T9")


class TestOwns:
    def test_exact(self):
        assert package_file.owns(["src/a.py"], "src/a.py")
        assert not package_file.owns(["src/a.py"], "src/b.py")

    def test_literal_names_a_file_or_a_folder(self):
        assert package_file.owns(["agent_tests"], "agent_tests")
        assert package_file.owns(["agent_tests"], "agent_tests/a.py")
        assert package_file.owns(["agent_tests"], "agent_tests/deep/b.py")
        assert not package_file.owns(["agent_tests"], "agent_tests_old/a.py")
        assert not package_file.owns(["agent_tests"], "x/agent_tests/a.py")

    def test_dir_prefix(self):
        assert package_file.owns(["src/"], "src/x/y.py")
        assert not package_file.owns(["src/"], "srcx/y.py")


    def test_star_does_not_cross_slash(self):
        assert package_file.owns(["src/*.py"], "src/a.py")
        assert not package_file.owns(["src/*.py"], "src/d/a.py")


    def test_double_star_crosses(self):
        assert package_file.owns(["tests/**"], "tests/a/b/c.py")
        assert package_file.owns(["**/*.md"], "a/b/c.md")
        assert not package_file.owns(["tests/**"], "other/a.py")


    def test_question_mark(self):
        assert package_file.owns(["a?.py"], "ab.py")
        assert not package_file.owns(["a?.py"], "a/.py")


    def test_regex_chars_are_literal(self):
        assert not package_file.owns(["a.py"], "abpy")
        assert package_file.owns(["a+b(1).py"], "a+b(1).py")


class TestCli:
    def test_ok_and_error(self, tmp_path):
        tmp = str(tmp_path)
        good = os.path.join(tmp, "T1.package.yaml")
        write(good, BASE_PKG.format(id="T1", report="/r"))
        res = run_script("package_file.py", good)
        assert res.returncode == 0, res.stderr
        assert res.stdout.strip() == "package_file: ok T1"
        bad = os.path.join(tmp, "T2.package.yaml")
        write(bad, "id: T2\n")
        res = run_script("package_file.py", bad)
        assert res.returncode == 2
        assert "objective" in res.stderr


    def test_usage(self):
        assert run_script("package_file.py").returncode == 2


@pytest.mark.parametrize("base", ["mian", "HEAD", "sha"])
def test_inside_a_repo_base_must_be_a_local_branch(tmp_path, monkeypatch, base):
    """The merge goes into base, so even the sha of a real commit is no use."""
    real = make_repo(str(tmp_path))
    monkeypatch.chdir(real)
    assert run_script("package_file.py", path(real)).returncode == 0
    base = git(real, "rev-parse", "HEAD").stdout.strip() if base == "sha" else base
    bad = path(real, text=BASE_PKG.format(id="T1", report="/r").replace("base: main", f"base: {base}"))
    res = run_script("package_file.py", bad)
    assert res.returncode == 2
    assert res.stderr == f"package_file: base must be a local branch, such as main; there is no branch {base}\n"


def refactor_text(block):
    return BASE_PKG.format(id="T1", report="/r") + "refactor:\n" + "".join(f"  {l}\n" for l in block)


def test_refactor_loads(repo):
    pkg = package_file.load(path(repo, text=refactor_text(['metric: "edges"', 'measure: "echo 3"'])))
    assert pkg["refactor"] == {"metric": "edges", "measure": "echo 3"}
    pkg = package_file.load(
        path(repo, text=refactor_text(["metric: m", "measure: x", "direction: higher", 'golden: ["a", "b"]']))
    )
    assert pkg["refactor"]["direction"] == "higher"


def test_refactor_problems(repo):
    cases = {
        "metric": ["measure: x"],
        "measure": ["metric: m"],
    }
    for word, block in cases.items():
        assert any(f"refactor: {word}" in p for p in problems(repo, refactor_text(block)))
    base = ["metric: m", "measure: x"]
    for extra, needle in (
        (["direction: sideways"], "direction"),
        (["golden: [1]"], "golden"),
        (['golden: [""]'], "golden"),
        (["golden: a"], "golden"),
        (["bogus: 1"], "bogus"),
    ):
        assert any(needle in p for p in problems(repo, refactor_text(base + extra))), extra
    assert any("refactor" in p for p in problems(repo, BASE_PKG.format(id="T1", report="/r") + "refactor: yes\n"))
    assert any("metric" in p for p in problems(repo, refactor_text(['metric: ""', "measure: x"])))
