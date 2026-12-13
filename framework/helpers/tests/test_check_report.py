import os
import stat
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

GOOD_REPORT = """IMPLEMENTATION_READY_FOR_REVIEW: T1

Head: {sha}

C1 holds: a works.
"""


class CheckReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.repo = make_repo(t)
        self.report = os.path.join(t, "T1-report.md")
        git(self.repo, "checkout", "-q", "-b", "pkg/T1")
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        self.sha = commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.herdr = os.path.join(t, "herdr")
        self.set_herdr(0, '{"result":{"agent":{"agent_status":"idle"}}}')
        self.write_pkg()
        self.write_report(GOOD_REPORT.format(sha=self.sha))

    def tearDown(self):
        self.tmp.cleanup()

    def write_pkg(self, extra="", text=None):
        body = text or BASE_PKG.format(id="T1", report=self.report) + extra
        write_package(self.repo, "T1", text=body)

    def write_report(self, text):
        write(self.report, text)

    def set_herdr(self, code, out, err=""):
        write(self.herdr, f"#!/bin/sh\ncat <<'EOF_OUT'\n{out}\nEOF_OUT\ncat >&2 <<'EOF_ERR'\n{err}\nEOF_ERR\nexit {code}\n")
        os.chmod(self.herdr, os.stat(self.herdr).st_mode | stat.S_IXUSR)

    def run_check(self, *flags):
        return run_script("check_report.py", self.repo, "T1", *flags, env={"HERDR_BIN": self.herdr})

    def assert_fail(self, name, *flags):
        res = self.run_check(*flags)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn(f"FAIL {name}:", res.stdout)
        self.assertIn("not ready (1 failed)", res.stdout)
        return res

    def test_all_pass(self):
        self.write_pkg("executor: t1-exec\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for name in ("marker", "commit", "clean", "agent", "claims", "owned", "secrets"):
            self.assertIn(f"ok {name}:", res.stdout)
        self.assertIn("check_report: ready", res.stdout)

    def test_marker_missing_file(self):
        os.remove(self.report)
        res = self.run_check()
        self.assertIn("FAIL marker:", res.stdout)
        self.assertEqual(res.returncode, 1)

    def test_marker_wrong_first_line(self):
        self.write_report(f"Done.\nIMPLEMENTATION_READY_FOR_REVIEW: T1\n{self.sha} C1\n")
        self.assert_fail("marker")

    def test_marker_wrong_id(self):
        self.write_report(f"IMPLEMENTATION_READY_FOR_REVIEW: T2\n{self.sha} C1\n")
        self.assert_fail("marker")

    def test_marker_leading_blank_lines_ok(self):
        self.write_report("\n\n" + GOOD_REPORT.format(sha=self.sha))
        self.assertEqual(self.run_check().returncode, 0)

    def test_marker_blocked_word_in_body(self):
        self.write_report(GOOD_REPORT.format(sha=self.sha) + "\nBLOCKED on X\n")
        self.assert_fail("marker")
        self.write_report(GOOD_REPORT.format(sha=self.sha) + "\nNOT IMPLEMENTED yet\n")
        self.assert_fail("marker")

    def test_marker_lowercase_blocked_is_fine(self):
        self.write_report(GOOD_REPORT.format(sha=self.sha) + "\nnothing blocked\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_commit_branch_missing(self):
        git(self.repo, "branch", "-m", "pkg/T1", "pkg/other")
        res = self.run_check()
        self.assertEqual(res.returncode, 1)
        self.assertIn("FAIL commit:", res.stdout)

    def test_commit_no_new_commits(self):
        git(self.repo, "branch", "-D", "pkg/T1")
        git(self.repo, "branch", "pkg/T1", "main")
        self.assert_fail("commit")

    def test_commit_sha_not_in_report(self):
        self.write_report(GOOD_REPORT.format(sha="deadbee"))
        self.assert_fail("commit")

    def test_commit_short_sha_prefix_ok(self):
        self.write_report(GOOD_REPORT.format(sha=self.sha[:7]))
        self.assertEqual(self.run_check().returncode, 0)

    def test_commit_too_short_prefix(self):
        self.write_report(GOOD_REPORT.format(sha=self.sha[:6]))
        self.assert_fail("commit")

    def test_clean_untracked_and_modified(self):
        write(os.path.join(self.repo, "new.txt"), "x")
        self.assert_fail("clean")
        os.remove(os.path.join(self.repo, "new.txt"))
        write(os.path.join(self.repo, "README.md"), "changed\n")
        self.assert_fail("clean")

    def test_clean_uses_worktree(self):
        wt = os.path.join(self.tmp.name, "wt")
        git(self.repo, "worktree", "add", "-q", wt, "pkg/T1")
        self.write_pkg(f"worktree: {wt}\n")
        self.assertEqual(self.run_check().returncode, 0)
        write(os.path.join(wt, "dirty.txt"), "x")
        self.assert_fail("clean")

    def test_clean_relative_worktree(self):
        wt = os.path.join(self.tmp.name, "wt")
        git(self.repo, "worktree", "add", "-q", wt, "pkg/T1")
        self.write_pkg("worktree: ../wt\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_agent_busy_fails(self):
        self.write_pkg("executor: t1-exec\n")
        self.set_herdr(0, '{"result":{"agent":{"agent_status":"working"}}}')
        res = self.assert_fail("agent")
        self.assertIn("working", res.stdout)

    def test_agent_done_ok(self):
        self.write_pkg("executor: t1-exec\n")
        self.set_herdr(0, '{"result":{"agent":{"agent_status":"done"}}}')
        self.assertEqual(self.run_check().returncode, 0)

    def test_agent_not_found_ok(self):
        self.write_pkg("executor: t1-exec\n")
        self.set_herdr(1, "", '{"error":{"code":"agent_not_found"}}')
        self.assertEqual(self.run_check().returncode, 0)

    def test_agent_not_found_on_stdout_ok(self):
        self.write_pkg("executor: t1-exec\n")
        self.set_herdr(1, '{"error":{"code":"agent_not_found"}}')
        self.assertEqual(self.run_check().returncode, 0)

    def test_agent_garbage_fails(self):
        self.write_pkg("executor: t1-exec\n")
        self.set_herdr(0, "nonsense")
        self.assert_fail("agent")

    def test_agent_herdr_missing_fails(self):
        self.write_pkg("executor: t1-exec\n")
        self.herdr = os.path.join(self.tmp.name, "nope")
        self.assert_fail("agent")

    def test_agent_skipped_flag_and_no_executor(self):
        self.set_herdr(0, '{"result":{"agent":{"agent_status":"working"}}}')
        self.assertEqual(self.run_check().returncode, 0)  # no executor field
        self.write_pkg("executor: t1-exec\n")
        res = self.run_check("--no-agent")
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("agent:", res.stdout)

    def test_claims_missing_id_and_whole_word(self):
        self.write_report(f"IMPLEMENTATION_READY_FOR_REVIEW: T1\n{self.sha}\nC10 only\n")
        self.assert_fail("claims")

    def test_owned_unowned_file(self):
        git(self.repo, "checkout", "-q", "pkg/T1")
        write(os.path.join(self.repo, "other", "z.py"), "1\n")
        sha = commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha))
        res = self.assert_fail("owned")
        self.assertIn("other/z.py", res.stdout)

    def test_owned_protected_file(self):
        self.write_pkg("protected_paths: [src/a.py]\n")
        self.assert_fail("owned")

    def _add_on_branch(self, path, content):
        git(self.repo, "checkout", "-q", "pkg/T1")
        write(os.path.join(self.repo, path), content)
        sha = commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha))

    def test_secret_line_detected_without_echo(self):
        secret = "AKIA" + "ABCDEFGHIJKLMNOP"  # pragma: allowlist secret
        text = BASE_PKG.format(id="T1", report=self.report).replace('owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]')
        self.write_pkg(text=text)
        self._add_on_branch("src/b.py", f"k = '{secret}'\n")
        res = self.assert_fail("secrets")
        self.assertIn("src/b.py:1", res.stdout)
        self.assertNotIn(secret, res.stdout + res.stderr)

    def test_secret_patterns(self):
        text = BASE_PKG.format(id="T1", report=self.report).replace('owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]')
        self.write_pkg(text=text)
        cases = {
            "p1.txt": "-----BEGIN RSA " + "PRIVATE KEY-----",
            "p2.txt": "t = gh" + "p_" + "a" * 36,
            "p3.txt": "t = xox" + "b-" + "1234567890ab",  # pragma: allowlist secret
            "p4.txt": "t = sk" + "-" + "a" * 20,
        }
        for name, line in cases.items():
            self._add_on_branch(name, "ok\n" + line + "\n")
        res = self.assert_fail("secrets")
        for name in cases:
            self.assertIn(f"{name}:2", res.stdout)

    def test_secret_file_name(self):
        text = BASE_PKG.format(id="T1", report=self.report).replace('owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]')
        self.write_pkg(text=text)
        self._add_on_branch("config/.env", "A=1\n")
        res = self.assert_fail("secrets")
        self.assertIn("config/.env", res.stdout)

    def test_env_example_not_secret(self):
        text = BASE_PKG.format(id="T1", report=self.report).replace('owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]')
        self.write_pkg(text=text)
        self._add_on_branch(".env.example", "A=1\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_re_review(self):
        self.assertEqual(self.run_check("--re-review").returncode, 1)
        self.write_report(GOOD_REPORT.format(sha=self.sha) + "\n## Addressed findings\n\n- F1 fixed\n")
        res = self.run_check("--re-review")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("ok re-review:", res.stdout)
        self.assertNotIn("re-review:", self.run_check().stdout)

    def test_usage_and_package_errors(self):
        self.assertEqual(run_script("check_report.py").returncode, 2)
        res = run_script("check_report.py", self.repo, "T9")
        self.assertEqual(res.returncode, 2)
        write(os.path.join(self.repo, ".planning/ledger/T3.package.yaml"), "id: T3\n")
        self.assertEqual(run_script("check_report.py", self.repo, "T3").returncode, 2)


if __name__ == "__main__":
    unittest.main()
