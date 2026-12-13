import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import (
    BASE_PKG,
    commit_all,
    git,
    make_repo,
    run_script,
    write,
    write_package,
)

AUTH = "## Merge authorized\n\nscope: pkg/T1 -> main\n"


class MergePackage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.repo = make_repo(t)
        self.report = os.path.join(t, "T1-report.md")
        git(self.repo, "checkout", "-q", "-b", "pkg/T1")
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.write_pkg()
        self.ledger("## ACCEPTED\n\nreviewed\n\n" + AUTH)

    def tearDown(self):
        self.tmp.cleanup()

    def write_pkg(self, checks='["true"]'):
        text = BASE_PKG.format(id="T1", report=self.report).replace('checks: ["true"]', f"checks: {checks}")
        write_package(self.repo, "T1", text=text)

    def ledger(self, text):
        write(os.path.join(self.repo, ".planning", "ledger", "T1.md"), "# T1\n\n" + text)

    def run_merge(self, *flags):
        return run_script("merge_package.py", self.repo, "T1", *flags)

    def head(self):
        return git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def status(self):
        return git(self.repo, "status", "--porcelain", "--", ".", ":(exclude).planning").stdout

    def assert_refused(self, code, text):
        before = self.head()
        res = self.run_merge()
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        self.assertIn(text, res.stderr)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.status(), "")
        return res

    def test_check_that_writes_a_file_before_the_merge_is_refused(self):
        self.write_pkg(checks='["touch stray.txt"]')
        res = self.run_merge()
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertIn("checks changed the tree", res.stderr)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%s").stdout.strip(), "init")

    def test_check_that_edits_a_file_after_the_merge_is_refused(self):
        self.write_pkg(checks='["test ! -f src/a.py || echo changed >> README.md"]')
        before = self.head()
        res = self.run_merge()
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertIn("checks changed the tree", res.stderr)
        self.assertEqual(self.head(), before)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "MERGE_HEAD")))

    def test_ledger_and_package_files_do_not_count_as_dirty(self):
        self.assertIn("?? .planning/", git(self.repo, "status", "--porcelain").stdout)
        self.assertEqual(self.run_merge().returncode, 0)

    def test_clean_merge(self):
        res = self.run_merge()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stdout, r"MERGED: T1 COMMIT=[0-9a-f]{40}")
        self.assertEqual(res.stdout.split("COMMIT=")[1].strip(), self.head())
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "src", "a.py")))
        msg = git(self.repo, "log", "-1", "--format=%s").stdout.strip()
        self.assertEqual(msg, "merge(T1): pkg/T1 into main")
        self.assertEqual(len(git(self.repo, "rev-list", "--parents", "-1", "HEAD").stdout.split()), 3)
        self.assertEqual(git(self.repo, "branch", "--list", "pkg/T1").stdout.strip(), "pkg/T1")

    def test_awaiting_integration_state_ok(self):
        self.ledger("## ACCEPTED\n\nx\n\n## AWAITING_INTEGRATION - queued\n\n" + AUTH)
        self.assertEqual(self.run_merge().returncode, 0)

    def test_no_ledger_file(self):
        os.remove(os.path.join(self.repo, ".planning", "ledger", "T1.md"))
        self.assert_refused(3, "not authorized")

    def test_wrong_state(self):
        for state in ("REVIEWING", "READY_FOR_REVIEW", "BLOCKED"):
            self.ledger(f"## {state}\n\nx\n\n" + AUTH)
            self.assert_refused(3, "not authorized")

    def test_last_state_wins(self):
        self.ledger("## ACCEPTED\n\nx\n\n" + AUTH + "\n## BLOCKED — why\n\nx\n")
        self.assert_refused(3, "not authorized")

    def test_no_merge_authorized_section(self):
        self.ledger("## ACCEPTED\n\nx\n")
        self.assert_refused(3, "not authorized")

    def test_scope_mismatch(self):
        self.ledger("## ACCEPTED\n\nx\n\n## Merge authorized\n\nscope: pkg/T1 -> develop\n")
        self.assert_refused(3, "not authorized")
        self.ledger("## ACCEPTED\n\nx\n\n## Merge authorized\n\nscope: pkg/T2 -> main\n")
        self.assert_refused(3, "not authorized")

    def test_authorization_text_in_non_heading_does_not_count(self):
        self.ledger("## ACCEPTED\n\nMerge authorized\nscope: pkg/T1 -> main\n")
        self.assert_refused(3, "not authorized")

    def test_already_integrated(self):
        self.ledger("## INTEGRATED\n\ndone\n")
        res = self.run_merge()
        self.assertEqual(res.returncode, 0)
        self.assertIn("already integrated", res.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "src", "a.py")))

    def test_dirty_tree(self):
        write(os.path.join(self.repo, "README.md"), "dirty\n")
        before = self.head()
        res = self.run_merge()
        self.assertEqual(res.returncode, 3)
        self.assertIn("not clean", res.stderr)
        self.assertEqual(self.head(), before)

    def test_untracked_counts_as_dirty(self):
        write(os.path.join(self.repo, "junk.txt"), "x")
        self.assertEqual(self.run_merge().returncode, 3)

    def test_wrong_current_branch(self):
        git(self.repo, "checkout", "-q", "-b", "other")
        before = self.head()
        res = self.run_merge()
        self.assertEqual(res.returncode, 3)
        self.assertIn("on branch other", res.stderr)
        self.assertEqual(self.head(), before)

    def test_unowned_file_in_delta(self):
        git(self.repo, "checkout", "-q", "pkg/T1")
        write(os.path.join(self.repo, "other", "z.py"), "1\n")
        commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.assert_refused(3, "other/z.py")
        self.assertFalse(os.path.exists(os.path.join(self.repo, "src", "a.py")))

    def test_protected_file_in_delta(self):
        text = BASE_PKG.format(id="T1", report=self.report) + "protected_paths: [src/a.py]\n"
        write_package(self.repo, "T1", text=text)
        self.assert_refused(3, "src/a.py")

    def test_conflict_aborts_and_leaves_tree_clean(self):
        write(os.path.join(self.repo, "src", "a.py"), "x = 2\n")
        main_head = commit_all(self.repo)
        res = self.run_merge()
        self.assertEqual(res.returncode, 4)
        self.assertIn("CONFLICT T1: src/a.py -- hand back to the executor", res.stderr)
        self.assertEqual(self.head(), main_head)
        self.assertEqual(self.status(), "")
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "MERGE_HEAD")))

    def test_post_merge_regression_aborts(self):
        self.write_pkg(checks="[\"! grep -q 'x = 1' src/a.py 2>/dev/null\"]")
        before = self.head()
        res = self.run_merge()
        self.assertEqual(res.returncode, 5, res.stderr)
        self.assertIn("grep", res.stderr)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.status(), "")
        self.assertFalse(os.path.exists(os.path.join(self.repo, "src", "a.py")))

    def test_failing_before_and_after_is_a_warning(self):
        self.write_pkg(checks='["false"]')
        res = self.run_merge()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("warning", res.stderr)
        self.assertIn("MERGED: T1", res.stdout)

    def test_fixed_by_merge_is_not_a_block(self):
        self.write_pkg(checks='["test -f src/a.py"]')
        self.assertEqual(self.run_merge().returncode, 0)

    def test_dry_run_changes_nothing(self):
        marker = os.path.join(self.tmp.name, "ran")
        self.write_pkg(checks=f'["touch {marker}"]')
        before = self.head()
        res = self.run_merge("--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("dry run", res.stdout)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.status(), "")
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "src", "a.py")))

    def test_dry_run_still_refuses_unauthorized(self):
        self.ledger("## REVIEWING\n\nx\n")
        res = self.run_merge("--dry-run")
        self.assertEqual(res.returncode, 3)

    def test_usage_and_package_errors(self):
        self.assertEqual(run_script("merge_package.py").returncode, 2)
        self.assertEqual(run_script("merge_package.py", self.repo, "T9").returncode, 2)


if __name__ == "__main__":
    unittest.main()
