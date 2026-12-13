import os
import re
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

## Spec coverage

- Feature A: done.
"""


def head(sha):
    return f"IMPLEMENTATION_READY_FOR_REVIEW: T1\n\nHead: {sha}\n\nC1 holds.\n\n"


class Base(unittest.TestCase):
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


class CheckReport(Base):
    def test_all_pass(self):
        self.write_pkg("executor: t1-exec\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for name in ("marker", "commit", "clean", "agent", "claims", "specs", "owned", "secrets"):
            self.assertIn(f"ok {name}:", res.stdout)
        self.assertIn("check_report: ready", res.stdout)

    def test_marker_missing_file(self):
        os.remove(self.report)
        res = self.run_check()
        self.assertIn("FAIL marker:", res.stdout)
        self.assertEqual(res.returncode, 1)

    def test_marker_wrong_first_line(self):
        self.write_report(f"Done.\nIMPLEMENTATION_READY_FOR_REVIEW: T1\n{self.sha} C1\n\n## Spec coverage\nFeature A\n")
        self.assert_fail("marker")

    def test_marker_wrong_id(self):
        self.write_report(f"IMPLEMENTATION_READY_FOR_REVIEW: T2\n{self.sha} C1\n\n## Spec coverage\nFeature A\n")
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
        self.write_report(f"IMPLEMENTATION_READY_FOR_REVIEW: T1\n{self.sha}\nC10 only\n\n## Spec coverage\nFeature A\n")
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

    # specs check

    def set_specs(self, line):
        text = BASE_PKG.format(id="T1", report=self.report)
        text = re.sub(r"^specs:.*$", line, text, flags=re.MULTILINE)
        self.write_pkg(text=text)

    def spec_fail(self, needle):
        res = self.assert_fail("specs")
        self.assertIn(needle, res.stdout)

    def test_specs_ok_detail(self):
        res = self.run_check()
        self.assertIn("ok specs:", res.stdout)

    def test_specs_none_ok(self):
        self.set_specs('specs_none: "tooling only"')
        self.write_report(GOOD_REPORT.format(sha=self.sha).split("## Spec coverage")[0])
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("ok specs: none: tooling only", res.stdout)

    def test_specs_missing_file(self):
        self.set_specs('specs: [".planning/specs/nope.md#Feature A"]')
        self.spec_fail(".planning/specs/nope.md")

    def test_specs_missing_heading(self):
        self.set_specs('specs: [".planning/specs/s.md#Feature B"]')
        self.spec_fail("Feature B")

    def test_specs_heading_is_not_prefix_or_body_text(self):
        write(os.path.join(self.repo, ".planning", "specs", "s.md"), "## Feature AB\n\nFeature A\n")
        self.spec_fail("Feature A")

    def test_specs_heading_with_closing_hashes(self):
        write(os.path.join(self.repo, ".planning", "specs", "s.md"), "### Feature A ###\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_specs_heading_case_sensitive(self):
        self.set_specs('specs: [".planning/specs/s.md#feature a"]')
        self.spec_fail("feature a")

    def test_specs_report_without_section(self):
        self.write_report(GOOD_REPORT.format(sha=self.sha).split("## Spec coverage")[0] + "Feature A\n")
        self.spec_fail("Spec coverage")

    def test_specs_section_title_case_insensitive(self):
        self.write_report(GOOD_REPORT.format(sha=self.sha).replace("## Spec coverage", "### SPEC COVERAGE"))
        self.assertEqual(self.run_check().returncode, 0)

    def test_specs_section_missing_ref(self):
        self.set_specs('specs: [".planning/specs/s.md#Feature A", ".planning/specs/s.md"]')
        res = self.assert_fail("specs")
        self.assertIn(".planning/specs/s.md", res.stdout)
        self.assertNotIn("missing: Feature A", res.stdout)

    def test_specs_mention_outside_section_fails(self):
        self.write_report(head(self.sha) + "Feature A is done.\n\n## Spec coverage\n\nnothing\n")
        self.spec_fail("Feature A")

    def test_specs_mention_after_section_ends_fails(self):
        self.write_report(head(self.sha) + "## Spec coverage\n\nnothing\n\n## Notes\n\nFeature A\n")
        self.spec_fail("Feature A")

    def test_specs_subheading_stays_in_section(self):
        self.write_report(head(self.sha) + "## Spec coverage\n\n### Detail\n\nFeature A\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_specs_section_ends_at_eof(self):
        self.write_report(head(self.sha) + "# Spec coverage\nFeature A")
        self.assertEqual(self.run_check().returncode, 0)

    def test_specs_path_ref_matched_by_path(self):
        self.set_specs('specs: [".planning/specs/s.md"]')
        self.write_report(head(self.sha) + "## Spec coverage\n\n.planning/specs/s.md fully\n")
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_specs_path_ref_not_matched_by_heading(self):
        self.set_specs('specs: [".planning/specs/s.md"]')
        self.spec_fail(".planning/specs/s.md")

    def test_specs_no_report(self):
        os.remove(self.report)
        res = self.run_check()
        self.assertIn("FAIL specs: no report", res.stdout)


class TestsKept(Base):
    """tests-kept and regression checks; main carries tests the branch may touch."""

    def setUp(self):
        super().setUp()
        t = self.repo
        write(os.path.join(t, "tests", "test_a.py"), "def test_a():\n    assert 1\n    assert 2\n")
        write(os.path.join(t, "tests", "old.test.js"), "it('x', () => { expect(1).toBe(1) })\n")
        commit_all(t, "tests")
        git(t, "checkout", "-q", "pkg/T1")
        git(t, "rebase", "-q", "main")
        sha = git(t, "rev-parse", "HEAD").stdout.strip()
        git(t, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha))

    def on_branch(self, files=(), delete=()):
        git(self.repo, "checkout", "-q", "pkg/T1")
        for path, text in files:
            write(os.path.join(self.repo, path), text)
        for path in delete:
            os.remove(os.path.join(self.repo, path))
        sha = commit_all(self.repo, "more")
        git(self.repo, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha))

    def test_untouched_passes(self):
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("ok tests-kept:", res.stdout)
        self.assertNotIn("regression", res.stdout)

    def test_deleted_test_file(self):
        self.on_branch(delete=["tests/test_a.py"])
        res = self.assert_fail("tests-kept")
        self.assertIn("tests/test_a.py (deleted test)", res.stdout)

    def test_deleted_non_test_file_ok(self):
        self.on_branch(delete=["src/a.py"])
        self.assertEqual(self.run_check().returncode, 0)

    def test_deleted_test_exempt(self):
        self.write_pkg('tests_may_change: ["tests/test_a.py", "tests/old.*"]\n')
        self.on_branch(delete=["tests/test_a.py"])
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_skip_marker_added(self):
        self.on_branch(files=[("src/a.py", "x = 1\n" + "@pytest.mark.skip\n")])
        res = self.assert_fail("tests-kept")
        self.assertIn("src/a.py:2 (skip marker)", res.stdout)

    def test_each_skip_marker(self):
        for marker in ("@pytest.mark.xfail", "pytest.skip(", "@unittest.skip", "self.skipTest(", "it.skip(",
                       "test.skip(", "describe.skip(", "xit(", "xdescribe(", "t.skip(", "@Disabled",
                       "#[ignore]", "x.only("):
            with self.subTest(marker=marker):
                self.on_branch(files=[("src/a.py", f"y\n{marker}\n")])
                self.assert_fail("tests-kept")

    def test_skip_lookalikes_ok(self):
        self.on_branch(files=[("src/a.py", "exit(1)\ngit.skip(1)\nskip = 1\n")])
        self.assertEqual(self.run_check().returncode, 0)

    def test_assertions_removed(self):
        self.on_branch(files=[("tests/test_a.py", "def test_a():\n    assert 1\n")])
        res = self.assert_fail("tests-kept")
        self.assertIn("tests/test_a.py (assertions removed: 1, added: 0)", res.stdout)

    def test_assertions_moved_ok(self):
        self.on_branch(files=[("tests/test_a.py", "def test_a():\n    assert 1\n    assert 3\n    assert 4\n")])
        self.assertEqual(self.run_check().returncode, 0)

    def test_assertions_removed_in_non_test_file_ignored(self):
        self.on_branch(files=[("src/a.py", "assert x\n")])
        self.on_branch(files=[("src/a.py", "x = 2\n")])
        self.assertEqual(self.run_check().returncode, 0)

    def test_assertions_removed_exempt(self):
        self.write_pkg('tests_may_change: ["tests/**"]\n')
        self.on_branch(files=[("tests/test_a.py", "def test_a():\n    pass\n")])
        self.assertEqual(self.run_check().returncode, 0)

    def reg(self, cmd):
        text = BASE_PKG.format(id="T1", report=self.report).replace(
            'evidence: "make test"}', f'evidence: "make test", regression_test: {cmd!r}}}'
        )
        self.write_pkg(text=text)

    def test_regression_pass(self):
        self.reg("grep -q fixed src/a.py && grep -q good tests/new.txt")
        self.on_branch(files=[("src/a.py", "fixed\n"), ("tests/new.txt", "good\n")])
        res = self.run_check()
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("ok regression: C1: fails on base, passes on head", res.stdout)

    def test_regression_passes_on_base(self):
        self.reg("true")
        res = self.assert_fail("regression")
        self.assertIn("C1: passes on base", res.stdout)

    def test_regression_fails_on_head(self):
        self.reg("false")
        res = self.assert_fail("regression")
        self.assertIn("C1: fails on head", res.stdout)

    def test_regression_uses_branch_tests_on_base(self):
        self.reg("grep -q good tests/new.txt")
        self.on_branch(files=[("tests/new.txt", "good\n")])
        res = self.assert_fail("regression")
        self.assertIn("passes on base", res.stdout)

    def test_regression_cleans_temp_dirs(self):
        import glob
        before = set(glob.glob(os.path.join(tempfile.gettempdir(), "regression-*")))
        self.reg("false")
        self.run_check()
        self.assertEqual(set(glob.glob(os.path.join(tempfile.gettempdir(), "regression-*"))), before)


if __name__ == "__main__":
    unittest.main()
