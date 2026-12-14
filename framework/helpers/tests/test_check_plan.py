import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, make_repo, run_script, write, write_package


class CheckPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = make_repo(self.tmp.name)
        os.makedirs(os.path.join(self.repo, "src"))
        os.makedirs(os.path.join(self.repo, "tests"))
        write(os.path.join(self.repo, "Makefile"), "test:\n\ttrue\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_plan(self, **edits):
        text = BASE_PKG.format(id="T1", report="r.md")
        for old, new in edits.items():
            old = old.replace("__", " ")
            self.assertIn(old, text)
            text = text.replace(old, new)
        write_package(self.repo, "T1", text=text)
        return run_script("check_plan.py", self.repo, "T1")

    def bad(self, expect, **edits):
        res = self.run_plan(**edits)
        self.assertEqual(res.returncode, 3, res.stderr)
        self.assertIn(f"check_plan: {expect}\n", res.stdout)

    def test_ok(self):
        res = self.run_plan()
        self.assertEqual((res.returncode, res.stdout), (0, "check_plan: ok T1\n"))

    def test_owned_paths(self):
        self.bad("owned path lib/a.py: lib does not exist", **{"src/a.py": "lib/a.py"})
        self.bad("owned path nope/x/: nope does not exist", **{"src/a.py": "nope/x/"})
        self.bad("owned path nope/*.py: nope does not exist", **{"src/a.py": "\"nope/*.py\""})
        self.assertEqual(self.run_plan(**{"src/a.py": "src/new/"}).returncode, 0)
        self.assertEqual(self.run_plan(**{"src/a.py": "\"src/*.py\""}).returncode, 0)
        self.assertEqual(self.run_plan(**{"src/a.py": "\"**/x\""}).returncode, 0)
        self.assertEqual(self.run_plan(**{"src/a.py": "README.md"}).returncode, 0)

    def test_protected_paths(self):
        edit = {"risk: LOW": "risk: LOW\nprotected_paths: [lib/x.py]"}
        self.bad("protected path lib/x.py does not exist", **edit)
        write(os.path.join(self.repo, "lib", "x.py"), "")
        self.assertEqual(self.run_plan(**edit).returncode, 0)
        res = self.run_plan(**{"risk: LOW": "risk: LOW\nprotected_paths: [gone/**]"})
        self.assertIn("protected path gone/**: gone does not exist", res.stdout)

    def test_check_commands(self):
        self.bad("check command `nosuchtool --x`: nosuchtool not found", **{'["true"]': '["nosuchtool --x"]'})
        self.bad("check command `./run.sh`: ./run.sh not found", **{'["true"]': '["./run.sh"]'})
        write(os.path.join(self.repo, "run.sh"), "")
        self.assertEqual(self.run_plan(**{'["true"]': '["FOO=1 ./run.sh a"]'}).returncode, 0)
        res = self.run_plan(**{'["true"]': '["echo \'x"]'})
        self.assertIn("check command `echo 'x`:", res.stdout)

    def test_regression_test(self):
        self.bad("check command `nosuchtool a`: nosuchtool not found",
                 **{"evidence: \"make test\"}": "evidence: \"make test\", regression_test: \"nosuchtool a\"}"})

    def test_make_target(self):
        self.assertEqual(self.run_plan(**{'["true"]': '["make test"]'}).returncode, 0)
        self.assertEqual(self.run_plan(**{'["true"]': '["make -j4"]'}).returncode, 0)
        self.bad("make target lint not in Makefile", **{'["true"]': '["make lint"]'})
        os.remove(os.path.join(self.repo, "Makefile"))
        self.assertEqual(self.run_plan(**{'["true"]': '["make lint"]'}).returncode, 0)

    def test_package_error(self):
        res = run_script("check_plan.py", self.repo, "NOPE")
        self.assertEqual(res.returncode, 2)
        self.assertIn("check_plan: ", res.stderr)


if __name__ == "__main__":
    unittest.main()
