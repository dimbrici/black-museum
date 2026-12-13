import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import BASE_PKG, commit_all, make_repo, run_script, write, write_package


class ReviewSnapshot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.repo = make_repo(t)
        self.report = os.path.join(self.repo, "reports", "T1.md")
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        write(os.path.join(self.repo, "src", "other.py"), "y = 1\n")
        commit_all(self.repo)
        self.snap = os.path.join(t, "snap.json")
        self.pkg("LOW")

    def tearDown(self):
        self.tmp.cleanup()

    def pkg(self, risk):
        text = BASE_PKG.format(id="T1", report=self.report).replace("risk: LOW", f"risk: {risk}")
        write_package(self.repo, "T1", text=text)

    def take(self):
        res = run_script("review_snapshot.py", self.repo, "T1", "take", self.snap)
        self.assertEqual(res.returncode, 0, res.stderr)

    def compare(self):
        return run_script("review_snapshot.py", self.repo, "T1", "compare", self.snap)

    def test_unchanged(self):
        self.take()
        res = self.compare()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "review_snapshot: unchanged (1 files)")

    def test_modified_owned_file(self):
        self.take()
        write(os.path.join(self.repo, "src", "a.py"), "x = 2\n")
        res = self.compare()
        self.assertEqual(res.returncode, 1)
        self.assertIn("changed: src/a.py", res.stdout)
        self.assertIn("status changed", res.stdout)

    def test_new_untracked_owned_file(self):
        self.take()
        write(os.path.join(self.repo, "tests", "new.py"), "z\n")
        res = self.compare()
        self.assertEqual(res.returncode, 1)
        self.assertIn("added: tests/new.py", res.stdout)

    def test_removed_owned_file(self):
        self.take()
        os.remove(os.path.join(self.repo, "src", "a.py"))
        res = self.compare()
        self.assertIn("removed: src/a.py", res.stdout)

    def test_head_moved(self):
        self.take()
        write(os.path.join(self.repo, "src", "other.py"), "y = 2\n")
        commit_all(self.repo)
        res = self.compare()
        self.assertEqual(res.returncode, 1)
        self.assertIn("HEAD moved", res.stdout)

    def test_high_risk_catches_unowned_change(self):
        self.take()
        write(os.path.join(self.repo, "src", "other.py"), "y = 3\n")
        # LOW: the status line differs, but no file hash does
        self.assertNotIn("changed: src/other.py", self.compare().stdout)
        self.pkg("HIGH")
        write(os.path.join(self.repo, "src", "other.py"), "y = 1\n")
        self.take()
        write(os.path.join(self.repo, "src", "other.py"), "y = 4\n")
        res = self.compare()
        self.assertEqual(res.returncode, 1)
        self.assertIn("changed: src/other.py", res.stdout)

    def test_low_risk_ignores_unowned_file_hash(self):
        self.take()
        write(os.path.join(self.repo, "notes.txt"), "n\n")
        self.assertNotIn("notes.txt:", self.compare().stdout)
        self.assertNotIn("added: notes.txt", self.compare().stdout)

    def test_planning_changes_ignored(self):
        self.pkg("HIGH")
        self.take()
        write(os.path.join(self.repo, ".planning", "ledger", "extra.md"), "n\n")
        write(os.path.join(self.repo, ".planning", "specs", "s.md"), "# changed\n")
        res = self.compare()
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_report_inside_tree_ignored(self):
        self.pkg("HIGH")
        self.take()
        write(self.report, "IMPLEMENTATION_READY_FOR_REVIEW: T1\n")
        res = self.compare()
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_errors(self):
        self.assertEqual(run_script("review_snapshot.py", self.repo, "T1").returncode, 2)
        self.assertEqual(run_script("review_snapshot.py", self.repo, "T1", "bogus", self.snap).returncode, 2)
        self.assertEqual(run_script("review_snapshot.py", self.repo, "NOPE", "take", self.snap).returncode, 2)
        self.assertEqual(self.compare().returncode, 2)
        write(self.snap, "not json")
        self.assertEqual(self.compare().returncode, 2)


if __name__ == "__main__":
    unittest.main()
