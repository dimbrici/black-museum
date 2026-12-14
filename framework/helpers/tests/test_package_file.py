import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import package_file
from pkgtest import BASE_PKG, run_script, write


class PackageFileLoad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, pkg_id="T1", text=None):
        p = os.path.join(self.repo, ".planning", "ledger", f"{pkg_id}.package.yaml")
        write(p, BASE_PKG.format(id=pkg_id, report="/tmp/r.md") if text is None else text)
        return p

    def problems(self, text, pkg_id="T1"):
        with self.assertRaises(package_file.PackageError) as ctx:
            package_file.load(self.path(pkg_id, text))
        return ctx.exception.problems

    def test_valid_loads(self):
        pkg = package_file.load(self.path())
        self.assertEqual(pkg["id"], "T1")
        self.assertEqual(pkg["branch"], "pkg/T1")

    def test_each_required_field_missing(self):
        required = ["id", "objective", "risk", "base", "branch", "owned_paths", "contract", "checks", "report"]
        for field in required:
            lines = BASE_PKG.format(id="T1", report="/tmp/r.md")
            if field == "contract":
                kept = [l for l in lines.splitlines() if not l.startswith("contract:") and not l.startswith("  - {")]
            else:
                kept = [l for l in lines.splitlines() if not l.startswith(field + ":")]
            probs = self.problems("\n".join(kept) + "\n")
            self.assertTrue(any(field in p for p in probs), (field, probs))

    def test_bad_risk(self):
        text = BASE_PKG.format(id="T1", report="/r").replace("risk: LOW", "risk: SEVERE")
        self.assertTrue(any("risk" in p for p in self.problems(text)))

    def test_unknown_key(self):
        text = BASE_PKG.format(id="T1", report="/r") + "ownd_paths: [x]\n"
        self.assertTrue(any("ownd_paths" in p for p in self.problems(text)))

    def test_id_must_match_file_name(self):
        text = BASE_PKG.format(id="T2", report="/r")
        self.assertTrue(any("file name" in p for p in self.problems(text, "T1")))

    def test_bad_id_pattern(self):
        text = BASE_PKG.format(id="1bad", report="/r")
        self.assertTrue(any("id" in p for p in self.problems(text, "1bad")))

    def test_branch_equals_base(self):
        text = BASE_PKG.format(id="T1", report="/r").replace("branch: pkg/T1", "branch: main")
        self.assertTrue(any("branch" in p for p in self.problems(text)))

    def test_contract_duplicate_and_bad_ids(self):
        text = BASE_PKG.format(id="T1", report="/r").replace(
            '  - {id: C1, claim: "a works", evidence: "make test"}',
            '  - {id: C1, claim: "a", evidence: "e"}\n  - {id: C1, claim: "b", evidence: "e"}\n  - {id: bad, claim: "c", evidence: "e"}',
        )
        probs = self.problems(text)
        self.assertTrue(any("duplicate" in p for p in probs))
        self.assertTrue(any("bad" in p for p in probs))

    def test_empty_lists_rejected(self):
        text = BASE_PKG.format(id="T1", report="/r").replace('checks: ["true"]', "checks: []")
        self.assertTrue(any("checks" in p for p in self.problems(text)))

    def test_all_problems_listed_at_once(self):
        probs = self.problems("id: T1\nrisk: NOPE\nzzz: 1\n")
        self.assertGreaterEqual(len(probs), 4)

    def test_not_a_mapping_and_bad_yaml(self):
        self.assertTrue(self.problems("- a\n- b\n"))
        self.assertTrue(self.problems("id: [unclosed\n"))

    def test_optional_fields(self):
        text = BASE_PKG.format(id="T1", report="/r") + "worktree: ../wt/T1\nexecutor: t1-exec\nskills: [code-factory]\nroute: high-risk\nplan: .planning/plans/p.md\nprotected_paths: [src/x.py]\n"
        pkg = package_file.load(self.path(text=text))
        self.assertEqual(pkg["worktree"], "../wt/T1")
        self.assertEqual(pkg["route"], "high-risk")
        self.assertEqual(pkg["plan"], ".planning/plans/p.md")

    def test_route_enum(self):
        self.assertEqual(package_file.ROUTES, ("low-risk", "medium-risk", "high-risk"))
        base = BASE_PKG.format(id="T1", report="/r")
        for route in package_file.ROUTES:
            self.assertEqual(package_file.load(self.path(text=base + f"route: {route}\n"))["route"], route)
        probs = self.problems(base + "route: full\n")
        self.assertIn("route must be one of low-risk|medium-risk|high-risk, got 'full'", probs)

    def test_plan_must_be_non_empty_string(self):
        base = BASE_PKG.format(id="T1", report="/r")
        for bad in ('""', "5"):
            self.assertTrue(any("plan" in p for p in self.problems(base + f"plan: {bad}\n")))

    def test_bad_optional_types(self):
        text = BASE_PKG.format(id="T1", report="/r") + "skills: code-factory\nworktree: 5\n"
        probs = self.problems(text)
        self.assertTrue(any("skills" in p for p in probs))
        self.assertTrue(any("worktree" in p for p in probs))

    def test_tests_may_change_and_regression_test(self):
        base = BASE_PKG.format(id="T1", report="/r")
        text = base.replace('evidence: "make test"}', 'evidence: "make test", regression_test: "make t"}')
        pkg = package_file.load(self.path(text=text + "tests_may_change: [\"tests/old/**\"]\n"))
        self.assertEqual(pkg["tests_may_change"], ["tests/old/**"])
        self.assertEqual(pkg["contract"][0]["regression_test"], "make t")

    def test_bad_tests_may_change_and_regression_test(self):
        base = BASE_PKG.format(id="T1", report="/r")
        probs = self.problems(base + "tests_may_change: tests/\n")
        self.assertTrue(any("tests_may_change" in p for p in probs))
        text = base.replace('evidence: "make test"}', 'evidence: "x", regression_test: 5}')
        probs = self.problems(text)
        self.assertTrue(any("regression_test" in p for p in probs))

    def spec_text(self, line):
        base = BASE_PKG.format(id="T1", report="/r")
        return re.sub(r"^specs:.*$", line, base, flags=re.MULTILINE)

    def test_specs_valid_and_refs(self):
        pkg = package_file.load(self.path(text=self.spec_text('specs: ["a/b.md#Login lockout", "c.md"]')))
        self.assertEqual(package_file.spec_refs(pkg), [("a/b.md", "Login lockout"), ("c.md", None)])

    def test_heading_may_contain_hash(self):
        pkg = package_file.load(self.path(text=self.spec_text('specs: ["a.md#C# notes"]')))
        self.assertEqual(package_file.spec_refs(pkg), [("a.md", "C# notes")])

    def test_specs_none(self):
        pkg = package_file.load(self.path(text=self.spec_text('specs_none: "tooling only"')))
        self.assertEqual(package_file.spec_refs(pkg), [])

    def test_specs_both_or_neither(self):
        both = self.spec_text('specs: ["a.md"]\nspecs_none: "x"')
        neither = self.spec_text("")
        for text in (both, neither):
            probs = self.problems(text)
            self.assertTrue(any("specs_none" in p and "specs" in p for p in probs), probs)

    def test_specs_bad_refs(self):
        for ref in ("/abs/s.md", "../s.md", "a/../s.md", "a/s.txt", "a.md#", "a.md#  ", "#Head", ""):
            probs = self.problems(self.spec_text(f'specs: ["{ref}"]'))
            self.assertTrue(any("specs" in p for p in probs), (ref, probs))

    def test_specs_bad_shapes(self):
        for line in ("specs: []", 'specs: "a.md"', "specs: [5]", 'specs_none: ""', "specs_none: [x]"):
            probs = self.problems(self.spec_text(line))
            self.assertTrue(any("specs" in p for p in probs), (line, probs))

    def test_find(self):
        p = self.path()
        self.assertEqual(package_file.find(self.repo, "T1"), p)
        with self.assertRaises(package_file.PackageError):
            package_file.find(self.repo, "T9")


class Owns(unittest.TestCase):
    def test_exact(self):
        self.assertTrue(package_file.owns(["src/a.py"], "src/a.py"))
        self.assertFalse(package_file.owns(["src/a.py"], "src/b.py"))

    def test_dir_prefix(self):
        self.assertTrue(package_file.owns(["src/"], "src/x/y.py"))
        self.assertFalse(package_file.owns(["src/"], "srcx/y.py"))

    def test_star_does_not_cross_slash(self):
        self.assertTrue(package_file.owns(["src/*.py"], "src/a.py"))
        self.assertFalse(package_file.owns(["src/*.py"], "src/d/a.py"))

    def test_double_star_crosses(self):
        self.assertTrue(package_file.owns(["tests/**"], "tests/a/b/c.py"))
        self.assertTrue(package_file.owns(["**/*.md"], "a/b/c.md"))
        self.assertFalse(package_file.owns(["tests/**"], "other/a.py"))

    def test_question_mark(self):
        self.assertTrue(package_file.owns(["a?.py"], "ab.py"))
        self.assertFalse(package_file.owns(["a?.py"], "a/.py"))

    def test_regex_chars_are_literal(self):
        self.assertFalse(package_file.owns(["a.py"], "abpy"))
        self.assertTrue(package_file.owns(["a+b(1).py"], "a+b(1).py"))


class Cli(unittest.TestCase):
    def test_ok_and_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "T1.package.yaml")
            write(good, BASE_PKG.format(id="T1", report="/r"))
            res = run_script("package_file.py", good)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), "package_file: ok T1")
            bad = os.path.join(tmp, "T2.package.yaml")
            write(bad, "id: T2\n")
            res = run_script("package_file.py", bad)
            self.assertEqual(res.returncode, 2)
            self.assertIn("objective", res.stderr)

    def test_usage(self):
        self.assertEqual(run_script("package_file.py").returncode, 2)


if __name__ == "__main__":
    unittest.main()
