import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, HELPERS_DIR, make_repo, run_script, write, write_package

FRAGMENTS = {
    "implementation.md": "EXEC {{id}} report={{report}}\n",
    "implementation-fix.md": "FIX cycle {{fix_cycle}} findings={{findings}}\n",
    "review-checked.md": "CHECKED {{id}} write={{report}}\n",
    "review.md": "REVIEW {{id}} write={{report}}\n",
    "review-full.md": "FULL review of {{id}}\n",
    "review-recheck.md": "RE-REVIEW {{id}} from {{findings}}\n",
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
    "---\nrole: reviewer\nskills:\n  - alpha\n  - gamma\n"
    "brief_sections:\n  - gamma#Mode: diff\n---\n\n# Reviewer\n"
)


MODELS = "implementation:\n  provider: p\n  model: m\n  size: {size}\n"
MEDIUM = {"risk: LOW": "risk: MEDIUM"}
HIGH = {"risk: LOW": "risk: HIGH"}


class BuildBriefTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.repo = make_repo(t)
        os.makedirs(os.path.join(self.repo, "src"))
        os.makedirs(os.path.join(self.repo, "tests"))
        self.roles = os.path.join(t, "roles")
        self.skills = os.path.join(t, "skills")
        self.out = os.path.join(t, "out", "brief.md")
        self.report = os.path.join(t, "T1-report.md")
        write(os.path.join(self.roles, "implementation.md"), IMPL_CARD)
        write(os.path.join(self.roles, "reviewer.md"), REV_CARD)
        self.models(size="large")
        for sid in ("alpha", "beta", "ops"):
            scope = "harness" if sid == "ops" else "portable"
            write(os.path.join(self.skills, sid, "SKILL.md"), SKILL_TMPL.format(id=sid, scope=scope))
        write(os.path.join(self.skills, "gamma", "SKILL.md"), GAMMA)
        for name, text in FRAGMENTS.items():
            write(os.path.join(self.skills, "deliver-task", "fragments", name), text)
        self.findings = os.path.join(t, "findings.md")
        write(self.findings, "finding 1\n")
        self.pkg(self.report)

    def tearDown(self):
        self.tmp.cleanup()

    def ledger(self, *sections):
        text = "# T1\n" + "".join(f"\n## {h}\n{b}\n" for h, b in sections)
        write(os.path.join(self.repo, ".planning", "ledger", "T1.md"), text)

    def models(self, size=None, text=None):
        write(os.path.join(self.roles, "models.yaml"), text if text is not None else MODELS.format(size=size))

    def pkg(self, report, **edits):
        text = BASE_PKG.format(id="T1", report=report)
        for old, new in edits.items():
            old = old.replace("__", " ")
            self.assertIn(old, text)
            text = text.replace(old, new)
        write_package(self.repo, "T1", text=text)

    def build(self, role, *extra, report=None, roles=None, skills=None):
        return run_script(
            "build_brief.py", self.repo, "T1", role,
            "--report", report or self.report, "--out", self.out,
            "--roles-dir", roles or self.roles, "--skills-dir", skills or self.skills,
            *extra,
        )

    def ok(self, role, *extra, **kw):
        res = self.build(role, *extra, **kw)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(self.out, encoding="utf-8") as fh:
            return fh.read(), json.loads(res.stdout)

    def refused(self, role, *extra, expect="", **kw):
        res = self.build(role, *extra, **kw)
        self.assertEqual(res.returncode, 2, res.stdout)
        self.assertIn("build_brief: ", res.stderr)
        self.assertIn(expect, res.stderr)
        self.assertFalse(os.path.exists(self.out))
        return res

    # layout and happy paths

    def test_implementation_brief(self):
        text, info = self.ok("implementation")
        self.assertTrue(text.startswith("# Package T1: implementation brief\n"))
        for want in (
            "Objective: do the thing", "Risk: LOW\nRoute: low-risk (risk tier LOW on a large implementation model)\nBase: main", "Branch: pkg/T1",
            "## Owned paths\n- src/a.py\n- tests/**", "## Protected paths\n- none",
            "- C1: a works Evidence: make test", "## Checks\n- `true`",
            "- .planning/specs/s.md#Feature A", f"EXEC T1 report={self.report}",
        ):
            self.assertIn(want, text)
        self.assertNotIn("Worktree:", text)
        self.assertNotIn("Executor report:", text)
        self.assertNotIn("Tests that may change", text)
        self.assertNotIn("FIX cycle", text)
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))
        self.assertEqual(info["route"], "low-risk")
        self.assertEqual(info["brief"], os.path.abspath(self.out))
        self.assertEqual(info["bytes"], len(text.encode()))
        want = [os.path.join(self.skills, s, "SKILL.md") for s in ("alpha", "beta")]
        self.assertEqual(info["skills"], want)

    def test_optional_header_parts(self):
        self.pkg(
            self.report,
            **{
                "risk: LOW": "risk: LOW\nworktree: /srv/wt\nprotected_paths: [lib/]\ntests_may_change: [\"t/**\"]",
                "{id: C1, claim: \"a works\", evidence: \"make test\"}":
                    "{id: C1, claim: \"a works\", evidence: \"make test\", regression_test: \"pytest -k c1\"}",
                "specs: [\".planning/specs/s.md#Feature A\"]": "specs_none: \"no spec\"",
            },
        )
        text, _ = self.ok("implementation")
        self.assertIn("Worktree: /srv/wt", text)
        self.assertIn("## Protected paths\n- lib/", text)
        self.assertIn("Regression test: `pytest -k c1`", text)
        self.assertIn("## Spec sections\nNone: no spec", text)
        self.assertIn("## Tests that may change\n- t/**", text)

    def test_header_is_not_substituted(self):
        self.pkg(self.report, **{"do the thing": "keep {{id}} raw"})
        text, _ = self.ok("implementation")
        self.assertIn("Objective: keep {{id}} raw", text)

    def test_fix_cycle(self):
        text, _ = self.ok("implementation", "--fix", "2", "--findings", self.findings)
        self.assertIn(f"FIX cycle 2 findings={self.findings}\n\nEXEC T1", text)

    def test_reviewer_brief(self):
        review = os.path.join(self.tmp.name, "T1-review.md")
        self.pkg(self.report, **MEDIUM)
        text, info = self.ok("reviewer", report=review)
        self.assertTrue(text.startswith("# Package T1: review brief\n"))
        self.assertIn("Risk: MEDIUM\nRoute: medium-risk (risk tier MEDIUM)\n", text)
        self.assertEqual(info["route"], "medium-risk")
        self.assertIn(f"Executor report: {self.report}", text)
        self.assertIn(f"CHECKED T1 write={review}", text)
        self.assertNotIn("REVIEW T1", text)
        self.assertNotIn("FULL review", text)
        self.assertNotIn("RE-REVIEW", text)
        want = [os.path.join(self.skills, s, "SKILL.md") for s in ("alpha", "gamma")]
        self.assertEqual(info["skills"], want)

    def test_reviewer_high_and_rereview(self):
        review = os.path.join(self.tmp.name, "T1-review.md")
        self.pkg(self.report, **{"risk: LOW": "risk: HIGH"})
        text, _ = self.ok("reviewer", "--findings", self.findings, report=review)
        order = [text.index(s) for s in ("RE-REVIEW T1", "REVIEW T1", "FULL review")]
        self.assertEqual(order, sorted(order))
        self.assertIn(f"from {self.findings}", text)

    def test_medium_rereview(self):
        review = os.path.join(self.tmp.name, "T1-review.md")
        self.pkg(self.report, **MEDIUM)
        text, _ = self.ok("reviewer", "--findings", self.findings, report=review)
        self.assertLess(text.index("RE-REVIEW T1"), text.index("CHECKED T1"))
        self.assertNotIn("\nREVIEW T1", text)
        self.assertNotIn("FULL review", text)

    def test_high_route_fragments(self):
        review = os.path.join(self.tmp.name, "T1-review.md")
        self.pkg(self.report, **{"risk: LOW": "risk: HIGH"})
        text, info = self.ok("reviewer", report=review)
        self.assertEqual(info["route"], "high-risk")
        self.assertIn("Route: high-risk (risk tier HIGH)", text)
        self.assertNotIn("CHECKED", text)
        self.assertLess(text.index("REVIEW T1"), text.index("FULL review"))

    def test_plan_is_high_route_without_full_review(self):
        review = os.path.join(self.tmp.name, "T1-review.md")
        self.pkg(self.report, **{"risk: LOW": "risk: LOW\nplan: .planning/plans/p.md"})
        text, info = self.ok("reviewer", report=review)
        self.assertEqual(info["route"], "high-risk")
        self.assertIn("Route: high-risk (one of several packages in plan .planning/plans/p.md)", text)
        self.assertIn("REVIEW T1", text)
        self.assertNotIn("FULL review", text)

    def test_low_risk_reviewer_refused(self):
        self.refused(
            "reviewer",
            expect="package T1 is on the low-risk route, which has no reviewer: accept it on the handoff check",
            report=os.path.join(self.tmp.name, "T1-review.md"),
        )

    def test_small_model_low_work_is_medium(self):
        self.models(size="small")
        text, info = self.ok("reviewer", report=os.path.join(self.tmp.name, "T1-review.md"))
        self.assertEqual(info["route"], "medium-risk")
        self.assertIn("Route: medium-risk (LOW work on a small implementation model)", text)
        self.assertIn("CHECKED T1", text)

    def test_medium_second_fix_refused(self):
        self.pkg(self.report, **MEDIUM)
        self.refused(
            "implementation", "--fix", "2", "--findings", self.findings,
            expect="the medium-risk route allows one fix cycle; a second failure moves the work to "
                   "high-risk: write a new package with route: high-risk",
        )
        text, _ = self.ok("implementation", "--fix", "1", "--findings", self.findings)
        self.assertIn("FIX cycle 1", text)

    def test_high_second_fix_ok(self):
        self.pkg(self.report, **{"risk: LOW": "risk: HIGH"})
        self.ok("implementation", "--fix", "2", "--findings", self.findings)

    def test_package_raises_route(self):
        self.pkg(self.report, **{"risk: LOW": "risk: LOW\nroute: high-risk"})
        text, info = self.ok("reviewer", report=os.path.join(self.tmp.name, "T1-review.md"))
        self.assertEqual(info["route"], "high-risk")
        self.assertIn("Route: high-risk (raised by the package (computed low-risk:", text)
        self.assertNotIn("FULL review", text)

    def test_package_lower_route_refused(self):
        self.pkg(self.report, **{"risk: LOW": "risk: MEDIUM\nroute: low-risk"})
        self.refused("implementation", expect="below the computed medium-risk")

    def test_size_needed_only_for_low(self):
        self.models(text="reviewer:\n  family: x\n")
        self.refused("implementation", expect="the implementation route needs size: small or size: large")
        self.pkg(self.report, **MEDIUM)
        self.ok("implementation")
        self.pkg(self.report, **{"risk: LOW": "risk: LOW\nplan: p.md"})
        self.ledger(("Plan checked", "result: match"))
        self.ok("implementation")

    def test_missing_models_file(self):
        os.remove(os.path.join(self.roles, "models.yaml"))
        self.refused("implementation", expect="models.yaml")

    def test_reviewer_ignores_package_skills(self):
        self.pkg(self.report, **{"risk: LOW": "risk: MEDIUM\nskills: [beta]"})
        review = os.path.join(self.tmp.name, "T1-review.md")
        _, info = self.ok("reviewer", report=review)
        self.assertEqual([os.path.basename(os.path.dirname(p)) for p in info["skills"]], ["alpha", "gamma"])

    # high-risk plan check and read-back

    MISSING = "high-risk package T1 needs a '## Plan checked' ledger section with 'result: match' (from the read-back) before implementation"

    def test_readback_brief(self):
        self.pkg(self.report, **HIGH)
        review = os.path.join(self.tmp.name, "T1-readback.md")
        text, info = self.ok("reviewer", "--readback", report=review)
        self.assertTrue(text.startswith("# Package T1: read-back brief\n"))
        self.assertIn(f"READBACK T1 to={review}", text)
        for no in ("REVIEW T1", "FULL review", "CHECKED", "## Mode: diff", "<!-- from"):
            self.assertNotIn(no, text)
        self.assertEqual(info["route"], "high-risk")

    def test_readback_refusals(self):
        review = os.path.join(self.tmp.name, "T1-readback.md")
        self.pkg(self.report, **MEDIUM)
        self.refused("reviewer", "--readback", expect="the read-back is only for the high-risk route", report=review)
        self.pkg(self.report, **HIGH)
        self.refused("implementation", "--readback", expect="--readback is for the reviewer role")
        self.refused("reviewer", "--readback", "--findings", self.findings, expect="--findings", report=review)
        self.refused("reviewer", "--readback", expect="report", report=self.report)

    def test_high_implementation_needs_ledger(self):
        self.pkg(self.report, **HIGH)
        self.refused("implementation", expect=self.MISSING)
        self.ledger(("Plan checked", "result: mismatch"))
        self.refused("implementation", expect=self.MISSING)
        self.ledger(("Other", "result: match"))
        self.refused("implementation", expect=self.MISSING)
        self.ledger(("Plan checked", "notes\n  result: match  "))
        text, _ = self.ok("implementation")
        self.assertIn("EXEC T1", text)

    def test_last_plan_checked_wins(self):
        self.pkg(self.report, **HIGH)
        self.ledger(("Plan checked", "result: match"), ("Plan checked (again)", "result: mismatch"))
        self.refused("implementation", expect=self.MISSING)
        self.ledger(("Plan checked", "result: mismatch"), ("Plan checked (again)", "result: match"))
        self.ok("implementation")

    def test_high_implementation_plan_check_fails(self):
        self.pkg(self.report, **HIGH)
        self.ledger(("Plan checked", "result: match"))
        os.rmdir(os.path.join(self.repo, "src"))
        self.refused("implementation", expect="plan check failed: owned path src/a.py: src does not exist")

    def test_high_fix_skips_plan_checks(self):
        self.pkg(self.report, **HIGH)
        os.rmdir(os.path.join(self.repo, "src"))
        self.ok("implementation", "--fix", "1", "--findings", self.findings)

    def test_medium_implementation_needs_no_ledger(self):
        self.pkg(self.report, **MEDIUM)
        os.rmdir(os.path.join(self.repo, "src"))
        self.ok("implementation")

    # sections

    def test_section_copy(self):
        review = os.path.join(self.tmp.name, "T1-review.md")
        self.pkg(self.report, **MEDIUM)
        text, _ = self.ok("reviewer", report=review)
        self.assertIn("<!-- from gamma SKILL.md -->\n## Mode: diff\n", text)
        self.assertIn("# not a heading\necho hi", text)
        self.assertIn("### Sub part\n\nkept too", text)
        self.assertNotIn("not copied", text)
        self.assertNotIn("stop before this", text)
        self.assertLess(text.index("CHECKED T1"), text.index("<!-- from gamma"))

    def test_section_missing_heading(self):
        write(os.path.join(self.roles, "reviewer.md"), REV_CARD.replace("Mode: diff", "Nope"))
        self.pkg(self.report, **MEDIUM)
        self.refused("reviewer", expect="Nope", report=os.path.join(self.tmp.name, "rv.md"))

    def test_section_from_harness_skill(self):
        write(os.path.join(self.roles, "reviewer.md"), REV_CARD.replace("gamma#", "ops#"))
        self.pkg(self.report, **MEDIUM)
        self.refused("reviewer", expect="harness skill ops", report=os.path.join(self.tmp.name, "rv.md"))

    # skills

    def test_package_skills_narrow(self):
        self.pkg(self.report, **{"risk: LOW": "risk: LOW\nskills: [beta, alpha]"})
        _, info = self.ok("implementation")
        self.assertEqual([os.path.basename(os.path.dirname(p)) for p in info["skills"]], ["beta", "alpha"])

    def test_package_skill_not_allowed(self):
        self.pkg(self.report, **{"risk: LOW": "risk: LOW\nskills: [gamma]"})
        self.refused("implementation", expect="gamma")

    def test_harness_skill_in_card(self):
        write(os.path.join(self.roles, "implementation.md"), IMPL_CARD.replace("beta", "ops"))
        self.refused("implementation", expect="harness skill ops is never passed to a worker")

    def test_missing_skill_file(self):
        os.remove(os.path.join(self.skills, "beta", "SKILL.md"))
        self.refused("implementation", expect="beta")

    # placeholders

    def test_unknown_placeholder(self):
        write(os.path.join(self.skills, "deliver-task", "fragments", "implementation.md"), "hi {{who}}\n")
        self.refused("implementation", expect="implementation.md")
        self.assertIn("who", self.build("implementation").stderr)

    def test_placeholder_value_missing(self):
        write(os.path.join(self.skills, "deliver-task", "fragments", "implementation.md"), "see {{findings}}\n")
        self.refused("implementation", expect="findings")

    # flags

    def test_bad_role(self):
        self.refused("planner", expect="role")

    def test_implementation_report_must_match(self):
        self.refused("implementation", expect="report", report=os.path.join(self.tmp.name, "other.md"))

    def test_relative_report_matches_after_normpath(self):
        self.pkg("notes/T1-report.md")
        self.ok("implementation", report="notes/../notes/T1-report.md")

    def test_reviewer_report_must_differ(self):
        self.refused("reviewer", expect="report")

    def test_fix_rules(self):
        for n in ("0", "4"):
            self.refused("implementation", "--fix", n, "--findings", self.findings, expect="fix")
        self.refused("implementation", "--fix", "1", expect="findings")
        self.refused("implementation", "--findings", self.findings, expect="fix")
        rv = os.path.join(self.tmp.name, "rv.md")
        self.refused("reviewer", "--fix", "1", "--findings", self.findings, expect="fix", report=rv)

    def test_findings_must_exist(self):
        self.refused("implementation", "--fix", "1", "--findings", "nope.md", expect="nope.md")

    def test_relative_findings_joined_onto_repo(self):
        write(os.path.join(self.repo, "f.md"), "x\n")
        text, _ = self.ok("implementation", "--fix", "1", "--findings", "f.md")
        self.assertIn("findings=f.md", text)

    def test_relative_out_joined_onto_repo(self):
        res = run_script(
            "build_brief.py", self.repo, "T1", "implementation", "--report", self.report,
            "--out", "briefs/T1.brief.md", "--roles-dir", self.roles, "--skills-dir", self.skills,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        out = os.path.join(self.repo, "briefs", "T1.brief.md")
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(json.loads(res.stdout)["brief"], os.path.abspath(out))

    def test_unknown_package(self):
        res = run_script(
            "build_brief.py", self.repo, "NOPE", "implementation", "--report", self.report,
            "--out", self.out, "--roles-dir", self.roles, "--skills-dir", self.skills,
        )
        self.assertEqual(res.returncode, 2)
        self.assertFalse(os.path.exists(self.out))


class RealFrameworkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = make_repo(self.tmp.name)
        fw = os.path.dirname(HELPERS_DIR)
        self.roles = os.path.join(fw, "roles")
        self.skills = os.path.join(fw, "skills")
        self.report = os.path.join(self.tmp.name, "T1-report.md")
        self.findings = os.path.join(self.tmp.name, "findings.md")
        write(self.findings, "x\n")

    def tearDown(self):
        self.tmp.cleanup()

    def brief(self, role, *extra, risk="LOW", readback=False):
        os.makedirs(os.path.join(self.repo, "src"), exist_ok=True)
        os.makedirs(os.path.join(self.repo, "tests"), exist_ok=True)
        if risk == "HIGH" and role == "implementation" and not extra:
            write(os.path.join(self.repo, ".planning", "ledger", "T1.md"), "## Plan checked\nresult: match\n")
        text = BASE_PKG.format(id="T1", report=self.report).replace("risk: LOW", f"risk: {risk}")
        write_package(self.repo, "T1", text=text)
        report = self.report if role == "implementation" else os.path.join(self.tmp.name, "rv.md")
        out = os.path.join(self.tmp.name, "out", "b.md")
        res = run_script(
            "build_brief.py", self.repo, "T1", role, "--report", report, "--out", out,
            "--roles-dir", self.roles, "--skills-dir", self.skills, *extra,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(out, encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("{{", text)
        return text

    def test_implementation(self):
        self.brief("implementation")

    def test_implementation_fix_cycle(self):
        self.brief("implementation", "--fix", "1", "--findings", self.findings)

    def test_reviewer_medium(self):
        fragment = os.path.join(self.skills, "deliver-task", "fragments", "review-checked.md")
        if not os.path.isfile(fragment):
            self.skipTest("review-checked.md not written yet")
        self.assertIn("## Mode: diff", self.brief("reviewer", risk="MEDIUM"))

    def test_implementation_high(self):
        self.assertIn("Route: high-risk", self.brief("implementation", risk="HIGH"))

    def test_readback(self):
        fragment = os.path.join(self.skills, "deliver-task", "fragments", "readback.md")
        if not os.path.isfile(fragment):
            self.skipTest("readback.md not written yet")
        self.assertIn("read-back brief", self.brief("reviewer", "--readback", risk="HIGH"))

    def test_reviewer_high(self):
        text = self.brief("reviewer", risk="HIGH")
        self.assertIn("## Mode: diff", text)
        self.assertIn("RC1", text)


if __name__ == "__main__":
    unittest.main()
