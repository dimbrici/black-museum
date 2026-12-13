import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, make_repo, run_script, write, write_package

DIFFERENT = (
    "implementation:\n  provider: p\n  model: m1\n  family: gpt\n"
    "reviewer:\n  provider: q\n  model: m2\n  family: deepseek\n"
)
SAME = DIFFERENT.replace("family: deepseek", "family:  GPT ")
NO_FAMILY = "implementation:\n  provider: p\n  model: m1\n  family: gpt\nreviewer:\n  provider: q\n  model: m2\n"


class CheckFamily(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = make_repo(self.tmp.name)
        self.models = os.path.join(self.tmp.name, "models.yaml")

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, models, risk="LOW", pkg_id="T1"):
        write(self.models, models)
        report = os.path.join(self.tmp.name, "r.md")
        text = BASE_PKG.format(id="T1", report=report).replace("risk: LOW", f"risk: {risk}")
        write_package(self.repo, "T1", text=text)
        return run_script("check_family.py", self.models, self.repo, pkg_id)

    def test_low_risk_allows_same_family(self):
        res = self.run_check(SAME, "LOW")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("same family allowed", res.stdout)

    def test_high_different_family_ok(self):
        res = self.run_check(DIFFERENT, "HIGH")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("check_family: ok", res.stdout)

    def test_high_same_family_refused(self):
        res = self.run_check(SAME, "HIGH")
        self.assertEqual(res.returncode, 3)
        self.assertIn("equals the executor family", res.stderr)

    def test_high_missing_family_refused(self):
        res = self.run_check(NO_FAMILY, "HIGH")
        self.assertEqual(res.returncode, 3)
        self.assertIn("needs `family`", res.stderr)

    def test_missing_package_is_usage_error(self):
        write(self.models, DIFFERENT)
        res = run_script("check_family.py", self.models, self.repo, "NOPE")
        self.assertEqual(res.returncode, 2)

    def test_wrong_arg_count(self):
        self.assertEqual(run_script("check_family.py").returncode, 2)


if __name__ == "__main__":
    unittest.main()
