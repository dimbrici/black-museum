import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

sys.path.insert(0, HELPERS_DIR)
import checks_record

FRAGMENTS = {
    "implementation.md": "EXEC {{id}} report={{report}}\n",
    "implementation-fix.md": "FIX cycle {{fix_cycle}} findings={{findings}}\n",
    "implementation-merge.md": "MERGE {{base}} for {{id}}\n",
    "review-cases.md": "CASES {{id}} in={{report}}.cases\n",
    "review-checked.md": "CHECKED {{id}} write={{report}}\n",
    "review.md": "REVIEW {{id}} write={{report}}\n",
    "review-full.md": "FULL review of {{id}}\n",
    "review-recheck.md": "RE-REVIEW {{id}} from {{findings}}\n",
    "implementation-refactor.md": "REFACTOR-IMPL {{id}}\n",
    "review-refactor.md": "REFACTOR-REVIEW {{id}}\n",
    "readback.md": "READBACK {{id}} to={{report}}\n",
}
SKILL_TMPL = "---\nname: {id}\nmetadata:\n  scope: {scope}\n---\n\n# {id}\n\nbody of {id}\n"
GAMMA = """---
name: gamma
metadata:
  scope: portable
---

# gamma

## Intro

not copied

## Mode: diff

Look at the diff.

```bash
# not a heading
echo hi
```

### Sub part

kept too

## Mode: other

stop before this
"""
IMPL_CARD = "---\nrole: implementation\nskills:\n  - alpha\n  - beta\n---\n\n# Executor\n"
REV_CARD = (
    "---\nrole: reviewer\nskills:\n  - alpha\n  - gamma\nbrief_sections:\n  - gamma#Mode: diff\n---\n\n# Reviewer\n"
)


MEDIUM = {"risk: LOW": "risk: MEDIUM"}
HIGH = {"risk: LOW": "risk: HIGH"}


MISSING = "high-risk package T1 needs a '## Plan checked' ledger section with 'result: match' (from the read-back) before implementation"


class Brief:
    def __init__(self, tmp):
        self.tmp = tmp
        t = tmp
        self.repo = make_repo(t)
        os.makedirs(os.path.join(self.repo, "src"))
        os.makedirs(os.path.join(self.repo, "tests"))
        self.roles = os.path.join(t, "roles")
        self.skills = os.path.join(t, "skills")
        self.out = os.path.join(t, "out", "brief.md")
        self.report = os.path.join(t, "T1-report.md")
        write(os.path.join(self.roles, "implementation.md"), IMPL_CARD)
        write(os.path.join(self.roles, "reviewer.md"), REV_CARD)
        for sid in ("alpha", "beta", "ops"):
            scope = "harness" if sid == "ops" else "portable"
            write(os.path.join(self.skills, sid, "SKILL.md"), SKILL_TMPL.format(id=sid, scope=scope))
        write(os.path.join(self.skills, "gamma", "SKILL.md"), GAMMA)
        for name, text in FRAGMENTS.items():
            write(os.path.join(self.skills, "deliver-task", "fragments", name), text)
        self.findings = os.path.join(t, "findings.md")
        write(self.findings, "finding 1\n")
        self.pkg(self.report)

    def ledger(self, *sections):
        text = "# T1\n" + "".join(f"\n## {h}\n{b}\n" for h, b in sections)
        write(os.path.join(self.repo, ".planning", "ledger", "T1.md"), text)

    def pkg(self, report, **edits):
        text = BASE_PKG.format(id="T1", report=report)
        for old, new in edits.items():
            old = old.replace("__", " ")
            assert old in text
            text = text.replace(old, new)
        write_package(self.repo, "T1", text=text)

    def build(self, role, *extra, report=None, roles=None, skills=None):
        return run_script(
            "build_brief.py",
            self.repo,
            "T1",
            role,
            "--report",
            report or self.report,
            "--out",
            self.out,
            "--roles-dir",
            roles or self.roles,
            "--skills-dir",
            skills or self.skills,
            *extra,
        )

    def ok(self, role, *extra, **kw):
        res = self.build(role, *extra, **kw)
        assert res.returncode == 0, res.stderr
        with open(self.out, encoding="utf-8") as fh:
            return fh.read(), json.loads(res.stdout)

    def refused(self, role, *extra, expect="", **kw):
        res = self.build(role, *extra, **kw)
        assert res.returncode == 2, res.stdout
        assert "build_brief: " in res.stderr
        assert expect in res.stderr
        assert not os.path.exists(self.out)
        return res


class Real:
    def __init__(self, tmp):
        self.tmp = tmp
        self.repo = make_repo(tmp)
        fw = os.path.dirname(HELPERS_DIR)
        self.roles = os.path.join(fw, "roles")
        self.skills = os.path.join(fw, "skills")
        self.report = os.path.join(tmp, "T1-report.md")
        self.findings = os.path.join(tmp, "findings.md")
        write(self.findings, "x\n")

    def brief(self, role, *extra, risk="LOW", readback=False, refactor=""):
        os.makedirs(os.path.join(self.repo, "src"), exist_ok=True)
        os.makedirs(os.path.join(self.repo, "tests"), exist_ok=True)
        if risk == "HIGH" and role == "implementation" and not extra:
            write(os.path.join(self.repo, ".planning", "ledger", "T1.md"), "## Plan checked\nresult: match\n")
        text = BASE_PKG.format(id="T1", report=self.report).replace("risk: LOW", f"risk: {risk}") + refactor
        write_package(self.repo, "T1", text=text)
        report = self.report if role == "implementation" else os.path.join(self.tmp, "rv.md")
        out = os.path.join(self.tmp, "out", "b.md")
        res = run_script(
            "build_brief.py",
            self.repo,
            "T1",
            role,
            "--report",
            report,
            "--out",
            out,
            "--roles-dir",
            self.roles,
            "--skills-dir",
            self.skills,
            *extra,
        )
        assert res.returncode == 0, res.stderr
        with open(out, encoding="utf-8") as fh:
            text = fh.read()
        assert "{{" not in text
        return text


@pytest.fixture
def env(tmp_path):
    return Brief(str(tmp_path))


@pytest.fixture
def real(tmp_path):
    return Real(str(tmp_path))


def test_implementation_brief(env):
    text, info = env.ok("implementation")
    assert text.startswith("# Package T1: implementation brief\n")
    for want in (
        "Objective: do the thing",
        "Risk: LOW\nRoute: low-risk (risk tier LOW)\nBase: main",
        "Branch: pkg/T1",
        "## Owned paths\n- src/a.py\n- tests/**",
        "## Protected paths\n- none",
        "- C1: a works Evidence: make test",
        "## Checks\n- `true`",
        "- .planning/specs/s.md#Feature A",
        f"EXEC T1 report={env.report}",
    ):
        assert want in text
    assert "Worktree:" not in text
    assert "Executor report:" not in text
    assert "Tests that may change" not in text
    assert "FIX cycle" not in text
    assert text.endswith("\n") and not text.endswith("\n\n")
    assert info["route"] == "low-risk"
    assert info["brief"] == os.path.abspath(env.out)
    assert info["bytes"] == len(text.encode())
    want = [os.path.join(env.skills, s, "SKILL.md") for s in ("alpha", "beta")]
    assert info["skills"] == want


def test_optional_header_parts(env):
    env.pkg(
        env.report,
        **{
            "risk: LOW": 'risk: LOW\nworktree: /srv/wt\nprotected_paths: [lib/]\ntests_may_change: ["t/**"]',
            '{id: C1, claim: "a works", evidence: "make test"}': '{id: C1, claim: "a works", evidence: "make test", regression_test: "pytest -k c1"}',
            'specs: [".planning/specs/s.md#Feature A"]': 'specs_none: "no spec"',
        },
    )
    text, _ = env.ok("implementation")
    assert "Worktree: /srv/wt" in text
    assert "## Protected paths\n- lib/" in text
    assert "Regression test: `pytest -k c1`" in text
    assert "## Spec sections\nNone: no spec" in text
    assert "## Tests that may change\n- t/**" in text


@pytest.mark.parametrize("role, risk, flags", [("implementation", "MEDIUM", []), ("reviewer", "MEDIUM", []), ("reviewer", "HIGH", ["--readback"])])
def test_design_and_notes_are_in_every_brief(real, role, risk, flags):
    more = 'design: "write it down first\\n\\nthen send"\nnotes: "ask before v2"\n'
    text = real.brief(role, *flags, risk=risk, refactor=more)
    assert "## Design\n" in text and "write it down first\n\nthen send" in text
    assert "## Notes\n" in text and "ask before v2" in text


def test_header_is_not_substituted(env):
    env.pkg(env.report, **{"do the thing": "keep {{id}} raw"})
    text, _ = env.ok("implementation")
    assert "Objective: keep {{id}} raw" in text


def test_fix_cycle(env):
    text, _ = env.ok("implementation", "--fix", "2", "--findings", env.findings)
    assert f"FIX cycle 2 findings={env.findings}\n\nEXEC T1" in text


def test_sorting_out_a_merge_is_for_the_executor(env):
    env.refused("reviewer", "--takes-base", expect="--takes-base", report="review.md")


def test_sorting_out_a_merge_needs_no_plan_check(env):
    env.pkg(env.report, **HIGH)
    text, _ = env.ok("implementation", "--takes-base")
    assert text.index("MERGE main for T1") < text.index("EXEC T1")


@pytest.mark.parametrize("risk", ["MEDIUM", "HIGH"])
def test_reviewer_is_asked_what_the_contract_did_about_each_bug(real, risk):
    text = real.brief("reviewer", risk=risk)
    assert "say what the contract did about it, in `plan`" in text
    for label in ("`missing`", "`wrong`", "`right`"):
        assert label in text


def test_reviewer_brief(env):
    review = os.path.join(env.tmp, "T1-review.md")
    env.pkg(env.report, **MEDIUM)
    text, info = env.ok("reviewer", report=review)
    assert text.startswith("# Package T1: review brief\n")
    assert "Risk: MEDIUM\nRoute: medium-risk (risk tier MEDIUM)\n" in text
    assert info["route"] == "medium-risk"
    assert f"Executor report: {env.report}" in text
    assert text.index(f"CASES T1 in={review}.cases") < text.index(f"CHECKED T1 write={review}")
    assert "REVIEW T1" not in text
    assert "FULL review" not in text
    assert "RE-REVIEW" not in text
    want = [os.path.join(env.skills, s, "SKILL.md") for s in ("alpha", "gamma")]
    assert info["skills"] == want


def test_reviewer_high_and_rereview(env):
    review = os.path.join(env.tmp, "T1-review.md")
    env.pkg(env.report, **{"risk: LOW": "risk: HIGH"})
    text, _ = env.ok("reviewer", "--findings", env.findings, report=review)
    order = [text.index(s) for s in ("RE-REVIEW T1", "CASES T1", "\nREVIEW T1", "FULL review")]
    assert order == sorted(order)
    assert f"from {env.findings}" in text


def test_medium_rereview(env):
    review = os.path.join(env.tmp, "T1-review.md")
    env.pkg(env.report, **MEDIUM)
    text, _ = env.ok("reviewer", "--findings", env.findings, report=review)
    assert text.index("RE-REVIEW T1") < text.index("CHECKED T1")
    assert "\nREVIEW T1" not in text
    assert "FULL review" not in text


def test_high_route_fragments(env):
    review = os.path.join(env.tmp, "T1-review.md")
    env.pkg(env.report, **{"risk: LOW": "risk: HIGH"})
    text, info = env.ok("reviewer", report=review)
    assert info["route"] == "high-risk"
    assert "Route: high-risk (risk tier HIGH)" in text
    assert "CHECKED" not in text
    assert text.index("REVIEW T1") < text.index("FULL review")


def test_plan_is_high_route_without_full_review(env):
    review = os.path.join(env.tmp, "T1-review.md")
    env.pkg(env.report, **{"risk: LOW": "risk: LOW\nplan: .planning/plans/p.md"})
    text, info = env.ok("reviewer", report=review)
    assert info["route"] == "high-risk"
    assert "Route: high-risk (one of several packages in plan .planning/plans/p.md)" in text
    assert "REVIEW T1" in text
    assert "FULL review" not in text


def test_low_risk_reviewer_refused(env):
    env.refused(
        "reviewer",
        expect="package T1 is on the low-risk route, which has no reviewer: accept it on the handoff check",
        report=os.path.join(env.tmp, "T1-review.md"),
    )


def test_recorded_metrics_keep_low_work_without_a_reviewer(env):
    checks_record.record(env.repo, "T1", "metrics", commit="abc", result="MEASURED", findings=["x"])
    env.refused(
        "reviewer",
        expect="package T1 is on the low-risk route, which has no reviewer: accept it on the handoff check",
        report=os.path.join(env.tmp, "T1-review.md"),
    )


def test_medium_second_fix_refused(env):
    env.pkg(env.report, **MEDIUM)
    env.refused(
        "implementation",
        "--fix",
        "2",
        "--findings",
        env.findings,
        expect="the medium-risk route allows one fix cycle; a second failure moves the work to "
        "high-risk: write a new package with route: high-risk",
    )
    text, _ = env.ok("implementation", "--fix", "1", "--findings", env.findings)
    assert "FIX cycle 1" in text


def test_high_second_fix_ok(env):
    env.pkg(env.report, **{"risk: LOW": "risk: HIGH"})
    env.ok("implementation", "--fix", "2", "--findings", env.findings)


def test_package_raises_route(env):
    env.pkg(env.report, **{"risk: LOW": "risk: LOW\nroute: high-risk"})
    text, info = env.ok("reviewer", report=os.path.join(env.tmp, "T1-review.md"))
    assert info["route"] == "high-risk"
    assert "Route: high-risk (raised by the package (computed low-risk:" in text
    assert "FULL review" not in text


def test_package_lower_route_refused(env):
    env.pkg(env.report, **{"risk: LOW": "risk: MEDIUM\nroute: low-risk"})
    env.refused("implementation", expect="below the computed medium-risk")


def test_reviewer_ignores_package_skills(env):
    env.pkg(env.report, **{"risk: LOW": "risk: MEDIUM\nskills: [beta]"})
    review = os.path.join(env.tmp, "T1-review.md")
    _, info = env.ok("reviewer", report=review)
    assert [os.path.basename(os.path.dirname(p)) for p in info["skills"]] == ["alpha", "gamma"]


def test_readback_brief(env):
    env.pkg(env.report, **HIGH)
    review = os.path.join(env.tmp, "T1-readback.md")
    text, info = env.ok("reviewer", "--readback", report=review)
    assert text.startswith("# Package T1: read-back brief\n")
    assert f"READBACK T1 to={review}" in text
    for no in ("REVIEW T1", "FULL review", "CHECKED", "## Mode: diff", "<!-- from"):
        assert no not in text
    assert info["route"] == "high-risk"


def test_readback_refusals(env):
    review = os.path.join(env.tmp, "T1-readback.md")
    env.pkg(env.report, **MEDIUM)
    env.refused("reviewer", "--readback", expect="the read-back is only for the high-risk route", report=review)
    env.pkg(env.report, **HIGH)
    env.refused("implementation", "--readback", expect="--readback is for the reviewer role")
    env.refused("reviewer", "--readback", "--findings", env.findings, expect="--findings", report=review)
    env.refused("reviewer", "--readback", expect="report", report=env.report)


def test_high_implementation_needs_ledger(env):
    env.pkg(env.report, **HIGH)
    env.refused("implementation", expect=MISSING)
    env.ledger(("Plan checked", "result: mismatch"))
    env.refused("implementation", expect=MISSING)
    env.ledger(("Other", "result: match"))
    env.refused("implementation", expect=MISSING)
    env.ledger(("Plan checked", "notes\n  result: match  "))
    text, _ = env.ok("implementation")
    assert "EXEC T1" in text


def test_last_plan_checked_wins(env):
    env.pkg(env.report, **HIGH)
    env.ledger(("Plan checked", "result: match"), ("Plan checked (again)", "result: mismatch"))
    env.refused("implementation", expect=MISSING)
    env.ledger(("Plan checked", "result: mismatch"), ("Plan checked (again)", "result: match"))
    env.ok("implementation")


def test_high_implementation_plan_check_fails(env):
    env.pkg(env.report, **HIGH)
    env.ledger(("Plan checked", "result: match"))
    os.rmdir(os.path.join(env.repo, "src"))
    env.refused("implementation", expect="plan check failed: owned path src/a.py: src does not exist")


def test_high_fix_skips_plan_checks(env):
    env.pkg(env.report, **HIGH)
    os.rmdir(os.path.join(env.repo, "src"))
    env.ok("implementation", "--fix", "1", "--findings", env.findings)


def test_medium_implementation_needs_no_ledger(env):
    env.pkg(env.report, **MEDIUM)
    os.rmdir(os.path.join(env.repo, "src"))
    env.ok("implementation")


def test_section_copy(env):
    review = os.path.join(env.tmp, "T1-review.md")
    env.pkg(env.report, **MEDIUM)
    text, _ = env.ok("reviewer", report=review)
    assert "<!-- from gamma SKILL.md -->\n## Mode: diff\n" in text
    assert "# not a heading\necho hi" in text
    assert "### Sub part\n\nkept too" in text
    assert "not copied" not in text
    assert "stop before this" not in text
    assert text.index("CHECKED T1") < text.index("<!-- from gamma")


def test_section_missing_heading(env):
    write(os.path.join(env.roles, "reviewer.md"), REV_CARD.replace("Mode: diff", "Nope"))
    env.pkg(env.report, **MEDIUM)
    env.refused("reviewer", expect="Nope", report=os.path.join(env.tmp, "rv.md"))


def test_section_from_harness_skill(env):
    write(os.path.join(env.roles, "reviewer.md"), REV_CARD.replace("gamma#", "ops#"))
    env.pkg(env.report, **MEDIUM)
    env.refused("reviewer", expect="harness skill ops", report=os.path.join(env.tmp, "rv.md"))


def test_package_skills_narrow(env):
    env.pkg(env.report, **{"risk: LOW": "risk: LOW\nskills: [beta, alpha]"})
    _, info = env.ok("implementation")
    assert [os.path.basename(os.path.dirname(p)) for p in info["skills"]] == ["beta", "alpha"]


def test_package_skill_not_allowed(env):
    env.pkg(env.report, **{"risk: LOW": "risk: LOW\nskills: [gamma]"})
    env.refused("implementation", expect="gamma")


def test_harness_skill_in_card(env):
    write(os.path.join(env.roles, "implementation.md"), IMPL_CARD.replace("beta", "ops"))
    env.refused("implementation", expect="harness skill ops is never passed to a worker")


def test_missing_skill_file(env):
    os.remove(os.path.join(env.skills, "beta", "SKILL.md"))
    env.refused("implementation", expect="beta")


def test_unknown_placeholder(env):
    write(os.path.join(env.skills, "deliver-task", "fragments", "implementation.md"), "hi {{who}}\n")
    env.refused("implementation", expect="implementation.md")
    assert "who" in env.build("implementation").stderr


def test_placeholder_value_missing(env):
    write(os.path.join(env.skills, "deliver-task", "fragments", "implementation.md"), "see {{findings}}\n")
    env.refused("implementation", expect="findings")


def test_bad_role(env):
    env.refused("planner", expect="role")


def test_implementation_report_must_match(env):
    env.refused("implementation", expect="report", report=os.path.join(env.tmp, "other.md"))


def test_relative_report_matches_after_normpath(env):
    env.pkg("notes/T1-report.md")
    env.ok("implementation", report="notes/../notes/T1-report.md")


def test_reviewer_report_must_differ(env):
    env.refused("reviewer", expect="report")


def test_fix_rules(env):
    for n in ("0", "4"):
        env.refused("implementation", "--fix", n, "--findings", env.findings, expect="fix")
    env.refused("implementation", "--fix", "1", expect="findings")
    env.refused("implementation", "--findings", env.findings, expect="fix")
    rv = os.path.join(env.tmp, "rv.md")
    env.refused("reviewer", "--fix", "1", "--findings", env.findings, expect="fix", report=rv)


def test_findings_must_exist(env):
    env.refused("implementation", "--fix", "1", "--findings", "nope.md", expect="nope.md")


def test_relative_findings_joined_onto_repo(env):
    write(os.path.join(env.repo, "f.md"), "x\n")
    text, _ = env.ok("implementation", "--fix", "1", "--findings", "f.md")
    assert "findings=f.md" in text


def test_relative_out_joined_onto_repo(env):
    res = run_script(
        "build_brief.py",
        env.repo,
        "T1",
        "implementation",
        "--report",
        env.report,
        "--out",
        "briefs/T1.brief.md",
        "--roles-dir",
        env.roles,
        "--skills-dir",
        env.skills,
    )
    assert res.returncode == 0, res.stderr
    out = os.path.join(env.repo, "briefs", "T1.brief.md")
    assert os.path.isfile(out)
    assert json.loads(res.stdout)["brief"] == os.path.abspath(out)


def test_unknown_package(env):
    res = run_script(
        "build_brief.py",
        env.repo,
        "NOPE",
        "implementation",
        "--report",
        env.report,
        "--out",
        env.out,
        "--roles-dir",
        env.roles,
        "--skills-dir",
        env.skills,
    )
    assert res.returncode == 2
    assert not os.path.exists(env.out)


def test_implementation(real):
    real.brief("implementation")


def test_implementation_fix_cycle(real):
    real.brief("implementation", "--fix", "1", "--findings", real.findings)


def test_implementation_that_sorts_out_a_merge(real):
    assert "did not go together with main" in real.brief("implementation", "--takes-base", risk="HIGH")


def test_reviewer_medium(real):
    fragment = os.path.join(real.skills, "deliver-task", "fragments", "review-checked.md")
    if not os.path.isfile(fragment):
        pytest.skip("review-checked.md not written yet")
    assert "## Mode: diff" in real.brief("reviewer", risk="MEDIUM")


def test_a_client_s_reviewer_is_told_the_command_it_has(real):
    text = real.brief("reviewer", "--client", risk="MEDIUM")
    assert "bm verdict T1 " in text
    assert real.repo in text
    assert "bm verdict" not in real.brief("reviewer", risk="MEDIUM")


def test_implementation_high(real):
    assert "Route: high-risk" in real.brief("implementation", risk="HIGH")


def test_readback(real):
    fragment = os.path.join(real.skills, "deliver-task", "fragments", "readback.md")
    if not os.path.isfile(fragment):
        pytest.skip("readback.md not written yet")
    assert "read-back brief" in real.brief("reviewer", "--readback", risk="HIGH")


def test_reviewer_high(real):
    text = real.brief("reviewer", risk="HIGH")
    assert "## Mode: diff" in text
    assert "RC1" in text


REFACTOR = (
    'metric: "check_scope edges"\nmeasure: "echo 106"\ngolden: ["cat a", "cat b"]\n'
)


def refactor_pkg(env, block=REFACTOR, **edits):
    text = BASE_PKG.format(id="T1", report=env.report)
    for old, new in edits.items():
        text = text.replace(old.replace("__", " "), new)
    write_package(env.repo, "T1", text=text + "refactor:\n" + "".join(f"  {l}\n" for l in block.splitlines()))


def test_refactor_header(env):
    refactor_pkg(env)
    text, _ = env.ok("implementation")
    assert "## Refactor\n- Metric: check_scope edges (lower is better)\n- Measure: `echo 106`\n" in text
    assert "- Golden: `cat a`, `cat b`" in text
    refactor_pkg(env, 'metric: m\nmeasure: x\ndirection: higher')
    text, _ = env.ok("implementation")
    assert "(higher is better)" in text and "- Golden: none" in text


def test_refactor_implementation_fragment(env):
    refactor_pkg(env)
    text, _ = env.ok("implementation")
    assert text.index("EXEC T1") < text.index("REFACTOR-IMPL T1")
    text, _ = env.ok("implementation", "--fix", "1", "--findings", env.findings)
    assert "REFACTOR-IMPL T1" in text


def test_refactor_review_fragment(env):
    review = os.path.join(env.tmp, "T1-review.md")
    refactor_pkg(env, **MEDIUM)
    text, _ = env.ok("reviewer", report=review)
    assert text.index("CHECKED T1") < text.index("REFACTOR-REVIEW T1")
    assert "REFACTOR-IMPL" not in text
    refactor_pkg(env, **HIGH)
    text, _ = env.ok("reviewer", report=review)
    assert text.index("FULL review") < text.index("REFACTOR-REVIEW T1")


def test_refactor_not_in_readback(env):
    refactor_pkg(env, **HIGH)
    text, _ = env.ok("reviewer", "--readback", report=os.path.join(env.tmp, "rb.md"))
    assert "READBACK T1" in text and "REFACTOR-REVIEW" not in text


def test_no_refactor_no_fragment_or_block(env):
    text, _ = env.ok("implementation")
    assert "REFACTOR" not in text and "## Refactor" not in text
    env.pkg(env.report, **MEDIUM)
    text, _ = env.ok("reviewer", report=os.path.join(env.tmp, "rv.md"))
    assert "REFACTOR" not in text


def test_real_refactor_fragments(real):
    refactor = "refactor:\n  metric: m\n  measure: echo 1\n"
    text = real.brief("implementation", refactor=refactor)
    assert "This package is a refactor" in text and "## Refactor" in text
    text = real.brief("reviewer", risk="MEDIUM", refactor=refactor)
    assert "This package is a refactor" in text
    assert "This package is a refactor" not in real.brief("reviewer", "--readback", risk="HIGH", refactor=refactor)


def said(env, *messages):
    write(os.path.join(env.repo, ".planning", "ledger", "T1.request.json"), json.dumps(messages))


@pytest.mark.parametrize("role", ["implementation", "reviewer"])
def test_the_request_comes_word_for_word_above_the_contract(env, role):
    env.pkg(env.report, **MEDIUM)
    said(env, "print `in 2.0s`\n\n## keep  this", "and that")
    text, _ = env.ok(role, report=env.report if role == "implementation" else "review.md")
    quoted = "> print `in 2.0s`\n>\n> ## keep  this\n\n> and that\n"
    assert 0 < text.index(quoted) < text.index("## Contract")


def test_a_long_history_keeps_the_newest_words_and_names_the_rest(env):
    said(env, "a" * 9000, "b" * 9000, "c" * 9000)
    text, _ = env.ok("implementation")
    assert "aaa" not in text and "bbb" not in text
    assert "c" * 9000 in text
    assert "2 earlier message(s) are left out here" in text
    assert ".planning/ledger/T1.request.json" in text


def test_without_a_saved_request_the_brief_has_no_such_section(env):
    assert "in their own words" not in env.ok("implementation")[0]


def test_an_unreadable_request_stops_the_brief(env):
    write(os.path.join(env.repo, ".planning", "ledger", "T1.request.json"), "{")
    env.refused("implementation", expect="T1.request.json")


# ---- what the checks on the finished change found ----


def raise_to(env, route):
    checks_record.record(env.repo, "T1", "raised", route=route, why=["touches: src/a.py"], commit="c1")
    checks_record.record(env.repo, "T1", "handoff", commit="c1", notes=["touches: src/a.py", "metrics: none"])


def test_a_raised_low_risk_package_gets_a_reviewer_who_sees_why(env):
    raise_to(env, "medium-risk")
    text, info = env.ok("reviewer", report=os.path.join(env.tmp, "T1-review.md"))
    assert info["route"] == "medium-risk"
    assert "Route: medium-risk (raised from low-risk by touches: src/a.py)\n" in text
    assert "## What the checks noted\n- touches: src/a.py\n- metrics: none\n" in text
    assert "CHECKED T1" in text and "FULL review" not in text


def test_a_raise_to_high_risk_gets_the_full_review(env):
    raise_to(env, "high-risk")
    text, _ = env.ok("reviewer", report=os.path.join(env.tmp, "T1-review.md"))
    assert "FULL review" in text


def test_a_fix_after_a_raise_to_high_risk_needs_no_plan_check(env):
    raise_to(env, "high-risk")
    env.ok("implementation", "--fix", "1", "--findings", env.findings)


@pytest.mark.parametrize(
    "listed, why",
    [
        ("checks: [{use: ownd, then: refuse}]\n", "checks.yaml: entry 1: no built-in check 'ownd'"),
        ("checks: [{run: no-such-program, then: refuse}]\n", "runs a program that is not there: no-such-program"),
    ],
)
def test_a_list_that_cannot_work_stops_before_coding(env, listed, why):
    write(os.path.join(env.repo, ".planning", "orch", "roles", "checks.yaml"), listed)
    env.refused("implementation", expect=why)


RULE_SPEC = (
    "## R3: Merges need a review\n"
    "A change needs a review.\n\n"
    "### More detail\n"
    "Keep this detail.\n\n"
    "## R4: Output stays clean\n"
    "Output has no noise.\n"
)


def _write_rules(repo):
    write(
        os.path.join(repo, "docs", "SPEC.md"),
        RULE_SPEC,
    )


def _rules_block_checks(text):
    assert "## Rules that must keep holding" in text
    assert (
        "These rules come from docs/SPEC.md and hold for this change, "
        "whatever it is about." in text
    )
    assert "### R3: Merges need a review" in text
    assert "A change needs a review.\n\n### More detail\nKeep this detail." in text
    assert "### R4: Output stays clean\nOutput has no noise." in text
    assert "\n## R3: Merges need a review\n" not in text
    spec_at = text.index("## Spec sections")
    rules_at = text.index("## Rules that must keep holding")
    assert rules_at > spec_at
    between = text[spec_at:rules_at]
    assert "\n## " not in between
    tests_at = text.find("## Tests that may change")
    if tests_at != -1:
        assert rules_at < tests_at


def test_rules_block_comes_right_after_spec_sections_in_implementation_brief(env):
    _write_rules(env.repo)
    env.pkg(
        env.report,
        **{'checks: ["true"]': 'checks: ["true"]\ntests_may_change: ["tests/test_a.py"]'},
    )
    text, _ = env.ok("implementation")
    _rules_block_checks(text)
    assert text.index("## Rules that must keep holding") < text.index(
        "## Tests that may change"
    )


def test_rules_block_is_in_review_brief(env):
    _write_rules(env.repo)
    env.pkg(env.report, **MEDIUM)
    text, _ = env.ok("reviewer", report=os.path.join(env.tmp, "T1-review.md"))
    _rules_block_checks(text)


def test_rules_block_is_in_readback_brief(env):
    _write_rules(env.repo)
    env.pkg(env.report, **HIGH)
    text, _ = env.ok(
        "reviewer", "--readback", report=os.path.join(env.tmp, "T1-readback.md")
    )
    _rules_block_checks(text)


def test_without_the_spec_file_the_brief_has_no_rules_block(env):
    text, _ = env.ok("implementation")
    assert "Rules that must keep holding" not in text


def test_bad_rules_file_refuses_the_brief_with_spec_path_and_exit_2(env):
    write(
        os.path.join(env.repo, "docs", "SPEC.md"),
        "# Notes\n\nNo rules here.\n",
    )
    env.refused("implementation", expect="docs/SPEC.md")


def test_double_rule_id_refuses_the_brief_and_names_the_id(env):
    write(
        os.path.join(env.repo, "docs", "SPEC.md"),
        "## R2: One\nA.\n## R2: Two\nB.\n",
    )
    env.refused("implementation", expect="R2")
