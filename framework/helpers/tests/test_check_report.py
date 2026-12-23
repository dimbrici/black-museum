import glob
import json
import os
import re
import shutil
import stat
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import (
    BASE_PKG,
    HELPERS_DIR,
    commit_all,
    git,
    make_repo,
    run_script,
    write,
    write_package,
)

sys.path.insert(0, HELPERS_DIR)
import check_report
import checks_record

GOOD_REPORT = """Head: {sha}

C1 holds: a works.

## Spec coverage

- Feature A: done.
"""


def head(sha):
    return f"Head: {sha}\n\nC1 holds.\n\n"


class Env:
    def __init__(self, tmp):
        self.tmp = tmp
        self.repo = make_repo(tmp)
        self.report = os.path.join(tmp, "T1-report.md")
        git(self.repo, "checkout", "-q", "-b", "pkg/T1")
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        self.sha = commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.herdr = os.path.join(tmp, "herdr")
        self.set_herdr(0, '{"result":{"agent":{"agent_status":"idle"}}}')
        self.bin = os.path.join(tmp, "bin")
        self.set_tools(crapper="echo '{:entries []}' > .metrics/crap.edn", dryer="echo '{:candidates []}' > .metrics/dry.edn")
        self.write_pkg()
        self.write_report(GOOD_REPORT.format(sha=self.sha), sha=self.sha)

    def write_pkg(self, extra="", text=None):
        body = text or BASE_PKG.format(id="T1", report=self.report) + extra
        write_package(self.repo, "T1", text=body)

    def write_result(self, payload):
        path = self.report + ".result.json"
        if payload is None:
            if os.path.exists(path):
                os.remove(path)
        elif isinstance(payload, str):
            write(path, payload)
        else:
            write(path, json.dumps(payload) + "\n")

    def write_report(self, text, sha=None):
        write(self.report, text)
        if sha is not None:
            self.write_result({"kind": "implementation", "outcome": "ready", "head_sha": sha, "reason": None, "summary": "done", "by": "orch_report"})

    def set_herdr(self, code, out, err=""):
        write(
            self.herdr,
            f"#!/bin/sh\ncat <<'EOF_OUT'\n{out}\nEOF_OUT\ncat >&2 <<'EOF_ERR'\n{err}\nEOF_ERR\nexit {code}\n",
        )
        os.chmod(self.herdr, os.stat(self.herdr).st_mode | stat.S_IXUSR)

    def set_tools(self, **bodies):
        """Fake crapper and dryer on PATH, so no test depends on the tools of the machine."""
        for name, body in bodies.items():
            path = os.path.join(self.bin, name)
            write(path, f"#!/bin/sh\nmkdir -p .metrics\n{body}\n")
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def run_check(self, *flags):
        path = self.bin + os.pathsep + os.environ["PATH"]
        return run_script("check_report.py", self.repo, "T1", *flags, env={"HERDR_BIN": self.herdr, "PATH": path})

    def assert_fail(self, name, *flags):
        res = self.run_check(*flags)
        assert res.returncode == 1, res.stdout + res.stderr
        assert f"FAIL {name}:" in res.stdout
        assert "not ready (1 failed)" in res.stdout
        return res

    def _add_on_branch(self, path, content):
        git(self.repo, "checkout", "-q", "pkg/T1")
        write(os.path.join(self.repo, path), content)
        sha = commit_all(self.repo)
        git(self.repo, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha), sha=sha)

    def set_specs(self, line):
        text = BASE_PKG.format(id="T1", report=self.report)
        text = re.sub(r"^specs:.*$", line, text, flags=re.MULTILINE)
        self.write_pkg(text=text)

    def spec_fail(self, needle):
        res = self.assert_fail("specs")
        assert needle in res.stdout


class KeptEnv(Env):
    """tests-kept and regression checks; main carries tests the branch may touch."""

    def __init__(self, tmp):
        super().__init__(tmp)
        t = self.repo
        write(os.path.join(t, "tests", "test_a.py"), "def test_a():\n    assert 1\n    assert 2\n")
        write(os.path.join(t, "tests", "old.test.js"), "it('x', () => { expect(1).toBe(1) })\n")
        commit_all(t, "tests")
        git(t, "checkout", "-q", "pkg/T1")
        git(t, "rebase", "-q", "main")
        sha = git(t, "rev-parse", "HEAD").stdout.strip()
        git(t, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha), sha=sha)

    def on_branch(self, files=(), delete=()):
        git(self.repo, "checkout", "-q", "pkg/T1")
        for path, text in files:
            write(os.path.join(self.repo, path), text)
        for path in delete:
            os.remove(os.path.join(self.repo, path))
        sha = commit_all(self.repo, "more")
        git(self.repo, "checkout", "-q", "main")
        self.write_report(GOOD_REPORT.format(sha=sha), sha=sha)

    def reg(self, cmd):
        text = BASE_PKG.format(id="T1", report=self.report).replace(
            'evidence: "make test"}', f'evidence: "make test", regression_test: {cmd!r}}}'
        )
        self.write_pkg(text=text)


@pytest.fixture
def env(tmp_path):
    return Env(str(tmp_path))


@pytest.fixture
def kept(tmp_path):
    return KeptEnv(str(tmp_path))


def test_all_pass(env):
    env.write_pkg("executor: t1-exec\n")
    res = env.run_check()
    assert res.returncode == 0, res.stdout + res.stderr
    for name in ("result", "commit", "clean", "agent", "claims", "specs", "owned", "secrets"):
        assert f"ok {name}:" in res.stdout
    assert "check_report: ready" in res.stdout


def test_ready_records_the_branch_head(env):
    env.write_pkg("executor: t1-exec\n")
    assert env.run_check().returncode == 0
    head = git(env.repo, "rev-parse", "pkg/T1").stdout.strip()
    with open(os.path.join(env.repo, ".planning", "ledger", "T1.checks.json")) as fh:
        record = json.load(fh)
    assert record["handoff"] == {"commit": head, "notes": ["metrics: no new CRAP above 10, no new duplication"]}
    assert record["metrics"]["result"] == "MEASURED"


def test_metrics_are_a_note_on_a_low_risk_package(env):
    res = env.run_check()
    assert "note metrics: no new CRAP above 10, no new duplication\n" in res.stdout
    assert res.returncode == 0


def test_metrics_are_recorded_on_every_route(env):
    env.write_pkg(text=BASE_PKG.format(id="T1", report=env.report).replace("risk: LOW", "risk: MEDIUM"))
    res = env.run_check()
    assert "note metrics:" in res.stdout
    assert res.returncode == 0


def test_metrics_not_run_when_another_check_fails(env):
    os.remove(env.report)
    assert "note metrics" not in env.run_check().stdout


def test_new_crap_is_a_note_and_does_not_move_the_route(env):
    env.set_tools(crapper="""if [ -f src/a.py ]; then
echo '{:entries [{:name "f", :namespace "m", :crap 20.0}]}' > .metrics/crap.edn
else echo '{:entries []}' > .metrics/crap.edn; fi""")
    res = env.run_check()
    assert res.returncode == 0, res.stdout
    assert "note metrics: 1 new finding(s): crap: m f 20.0 (new)\n" in res.stdout
    assert "check_report: ready" in res.stdout
    import choose_route
    assert choose_route.choose({"id": "T1", "risk": "LOW"})[0] == "low-risk"


def test_missing_tools_are_a_note(env):
    os.remove(os.path.join(env.bin, "crapper"))
    if shutil.which("crapper", path=os.environ["PATH"]):
        pytest.skip("a real crapper is installed")
    res = env.run_check()
    assert res.returncode == 0
    assert "note metrics: not measured: crapper is not installed\n" in res.stdout


def test_not_ready_records_nothing(env):
    os.remove(env.report)
    assert env.run_check().returncode == 1
    assert not os.path.exists(os.path.join(env.repo, ".planning", "ledger", "T1.checks.json"))


def test_result_missing_report_file(env):
    os.remove(env.report)
    res = env.run_check()
    assert "FAIL result:" in res.stdout
    assert res.returncode == 1


def test_result_empty_report_file(env):
    env.write_report("   \n")
    res = env.run_check()
    assert "FAIL result:" in res.stdout
    assert res.returncode == 1


def test_result_missing_result_file(env):
    env.write_result(None)
    res = env.run_check()
    assert "FAIL result:" in res.stdout
    assert "FAIL commit:" in res.stdout
    assert res.returncode == 1


def test_result_invalid_json(env):
    env.write_result("{bad")
    res = env.run_check()
    assert "FAIL result:" in res.stdout
    assert res.returncode == 1


@pytest.mark.parametrize("payload", [
    {"kind": "implementation", "outcome": "blocked", "head_sha": None, "reason": "stuck", "summary": ""},
    {"kind": "implementation", "outcome": "brief_rejected", "head_sha": None, "reason": "contradictory", "summary": ""},
    {"kind": "implementation", "outcome": "question", "head_sha": None, "reason": "which?", "summary": ""},
    {"kind": "implementation", "outcome": "no_report", "head_sha": None, "reason": "stopped", "summary": ""},
    {"kind": "review", "outcome": "ready", "head_sha": None, "reason": None, "summary": ""},
])
def test_result_non_ready_or_wrong_kind(env, payload):
    payload = {**payload, "head_sha": env.sha}
    env.write_result(payload)
    env.assert_fail("result")


def body(env, extra):
    return GOOD_REPORT.format(sha=env.sha) + "\n" + extra + "\n"


def test_result_blocked_word_in_body(env):
    env.write_report(body(env, "BLOCKED on X"))
    env.assert_fail("result")
    env.write_report(body(env, "NOT IMPLEMENTED yet"))
    env.assert_fail("result")


def test_result_lowercase_blocked_is_fine(env):
    env.write_report(body(env, "nothing blocked"))
    assert env.run_check().returncode == 0


def test_commit_branch_missing(env):
    git(env.repo, "branch", "-m", "pkg/T1", "pkg/other")
    res = env.run_check()
    assert res.returncode == 1
    assert "FAIL commit:" in res.stdout


def test_commit_no_new_commits(env):
    git(env.repo, "branch", "-D", "pkg/T1")
    git(env.repo, "branch", "pkg/T1", "main")
    env.assert_fail("commit")


def test_commit_head_sha_mismatch(env):
    env.write_result({"kind": "implementation", "outcome": "ready", "head_sha": "deadbee", "reason": None, "summary": "done"})
    env.assert_fail("commit")


def test_commit_head_sha_missing(env):
    env.write_result({"kind": "implementation", "outcome": "ready", "head_sha": None, "reason": None, "summary": "done"})
    env.assert_fail("commit")


def test_commit_short_sha_prefix_ok(env):
    env.write_result({"kind": "implementation", "outcome": "ready", "head_sha": env.sha[:7], "reason": None, "summary": "done"})
    assert env.run_check().returncode == 0


def test_commit_too_short_prefix(env):
    env.write_result({"kind": "implementation", "outcome": "ready", "head_sha": env.sha[:6], "reason": None, "summary": "done"})
    env.assert_fail("commit")


def test_clean_untracked_and_modified(env):
    write(os.path.join(env.repo, "new.txt"), "x")
    env.assert_fail("clean")
    os.remove(os.path.join(env.repo, "new.txt"))
    write(os.path.join(env.repo, "README.md"), "changed\n")
    env.assert_fail("clean")


def test_clean_uses_worktree(env):
    wt = os.path.join(env.tmp, "wt")
    git(env.repo, "worktree", "add", "-q", wt, "pkg/T1")
    env.write_pkg(f"worktree: {wt}\n")
    assert env.run_check().returncode == 0
    write(os.path.join(wt, "dirty.txt"), "x")
    env.assert_fail("clean")


def test_clean_relative_worktree(env):
    wt = os.path.join(env.tmp, "wt")
    git(env.repo, "worktree", "add", "-q", wt, "pkg/T1")
    env.write_pkg("worktree: ../wt\n")
    assert env.run_check().returncode == 0


def test_agent_busy_fails(env):
    env.write_pkg("executor: t1-exec\n")
    env.set_herdr(0, '{"result":{"agent":{"agent_status":"working"}}}')
    res = env.assert_fail("agent")
    assert "working" in res.stdout


def test_agent_done_ok(env):
    env.write_pkg("executor: t1-exec\n")
    env.set_herdr(0, '{"result":{"agent":{"agent_status":"done"}}}')
    assert env.run_check().returncode == 0


def test_agent_not_found_ok(env):
    env.write_pkg("executor: t1-exec\n")
    env.set_herdr(1, "", '{"error":{"code":"agent_not_found"}}')
    assert env.run_check().returncode == 0


def test_agent_not_found_on_stdout_ok(env):
    env.write_pkg("executor: t1-exec\n")
    env.set_herdr(1, '{"error":{"code":"agent_not_found"}}')
    assert env.run_check().returncode == 0


def test_agent_garbage_fails(env):
    env.write_pkg("executor: t1-exec\n")
    env.set_herdr(0, "nonsense")
    env.assert_fail("agent")


def test_agent_herdr_missing_fails(env):
    env.write_pkg("executor: t1-exec\n")
    env.herdr = os.path.join(env.tmp, "nope")
    env.assert_fail("agent")


def test_agent_skipped_flag_and_no_executor(env):
    env.set_herdr(0, '{"result":{"agent":{"agent_status":"working"}}}')
    assert env.run_check().returncode == 0  # no executor field
    env.write_pkg("executor: t1-exec\n")
    res = env.run_check("--no-agent")
    assert res.returncode == 0
    assert "agent:" not in res.stdout


def test_claims_missing_id_and_whole_word(env):
    env.write_report(f"{env.sha}\nC10 only\n\n## Spec coverage\nFeature A\n")
    env.assert_fail("claims")


def test_owned_unowned_file(env):
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "other", "z.py"), "1\n")
    sha = commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    env.write_report(GOOD_REPORT.format(sha=sha), sha=sha)
    res = env.assert_fail("owned")
    assert "other/z.py" in res.stdout


def test_owned_protected_file(env):
    env.write_pkg("protected_paths: [src/a.py]\n")
    env.assert_fail("owned")


def test_secret_line_detected_without_echo(env):
    secret = "AKIA" + "ABCDEFGHIJKLMNOP"  # pragma: allowlist secret
    text = BASE_PKG.format(id="T1", report=env.report).replace(
        'owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]'
    )
    env.write_pkg(text=text)
    env._add_on_branch("src/b.py", f"k = '{secret}'\n")
    res = env.assert_fail("secrets")
    assert "src/b.py:1" in res.stdout
    assert secret not in res.stdout + res.stderr


def test_secret_patterns(env):
    text = BASE_PKG.format(id="T1", report=env.report).replace(
        'owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]'
    )
    env.write_pkg(text=text)
    cases = {
        "p1.txt": "-----BEGIN RSA " + "PRIVATE KEY-----",
        "p2.txt": "t = gh" + "p_" + "a" * 36,
        "p3.txt": "t = xox" + "b-" + "1234567890ab",  # pragma: allowlist secret
        "p4.txt": "t = sk" + "-" + "a" * 20,
    }
    for name, line in cases.items():
        env._add_on_branch(name, "ok\n" + line + "\n")
    res = env.assert_fail("secrets")
    for name in cases:
        assert f"{name}:2" in res.stdout


def test_secret_file_name(env):
    text = BASE_PKG.format(id="T1", report=env.report).replace(
        'owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]'
    )
    env.write_pkg(text=text)
    env._add_on_branch("config/.env", "A=1\n")
    res = env.assert_fail("secrets")
    assert "config/.env" in res.stdout


def test_env_example_not_secret(env):
    text = BASE_PKG.format(id="T1", report=env.report).replace(
        'owned_paths: [src/a.py, "tests/**"]', 'owned_paths: ["**"]'
    )
    env.write_pkg(text=text)
    env._add_on_branch(".env.example", "A=1\n")
    assert env.run_check().returncode == 0


def test_re_review(env):
    assert env.run_check("--re-review").returncode == 1
    env.write_report(body(env, "## Addressed findings\n\n- F1 fixed"))
    res = env.run_check("--re-review")
    assert res.returncode == 0, res.stdout
    assert "ok re-review:" in res.stdout
    assert "re-review:" not in env.run_check().stdout


def test_usage_and_package_errors(env):
    assert run_script("check_report.py").returncode == 2
    res = run_script("check_report.py", env.repo, "T9")
    assert res.returncode == 2
    write(os.path.join(env.repo, ".planning/ledger/T3.package.yaml"), "id: T3\n")
    assert run_script("check_report.py", env.repo, "T3").returncode == 2


def test_specs_ok_detail(env):
    res = env.run_check()
    assert "ok specs:" in res.stdout


def test_specs_none_ok(env):
    env.set_specs('specs_none: "tooling only"')
    env.write_report(GOOD_REPORT.format(sha=env.sha).split("## Spec coverage")[0])
    res = env.run_check()
    assert res.returncode == 0, res.stdout
    assert "ok specs: none: tooling only" in res.stdout


def test_specs_missing_file(env):
    env.set_specs('specs: [".planning/specs/nope.md#Feature A"]')
    env.spec_fail(".planning/specs/nope.md")


def test_specs_missing_heading(env):
    env.set_specs('specs: [".planning/specs/s.md#Feature B"]')
    env.spec_fail("Feature B")


def test_specs_heading_is_not_prefix_or_body_text(env):
    write(os.path.join(env.repo, ".planning", "specs", "s.md"), "## Feature AB\n\nFeature A\n")
    env.spec_fail("Feature A")


def test_specs_heading_with_closing_hashes(env):
    write(os.path.join(env.repo, ".planning", "specs", "s.md"), "### Feature A ###\n")
    res = env.run_check()
    assert res.returncode == 0, res.stdout


def test_specs_heading_case_sensitive(env):
    env.set_specs('specs: [".planning/specs/s.md#feature a"]')
    env.spec_fail("feature a")


def test_specs_report_without_section(env):
    env.write_report(GOOD_REPORT.format(sha=env.sha).split("## Spec coverage")[0] + "Feature A\n")
    env.spec_fail("Spec coverage")


def test_specs_section_title_case_insensitive(env):
    env.write_report(GOOD_REPORT.format(sha=env.sha).replace("## Spec coverage", "### SPEC COVERAGE"))
    assert env.run_check().returncode == 0


def test_specs_section_missing_ref(env):
    env.set_specs('specs: [".planning/specs/s.md#Feature A", ".planning/specs/s.md"]')
    res = env.assert_fail("specs")
    assert ".planning/specs/s.md" in res.stdout
    assert "missing: Feature A" not in res.stdout


def test_specs_mention_outside_section_fails(env):
    env.write_report(head(env.sha) + "Feature A is done.\n\n## Spec coverage\n\nnothing\n")
    env.spec_fail("Feature A")


def test_specs_mention_after_section_ends_fails(env):
    env.write_report(head(env.sha) + "## Spec coverage\n\nnothing\n\n## Notes\n\nFeature A\n")
    env.spec_fail("Feature A")


def test_specs_subheading_stays_in_section(env):
    env.write_report(head(env.sha) + "## Spec coverage\n\n### Detail\n\nFeature A\n")
    assert env.run_check().returncode == 0


def test_specs_section_ends_at_eof(env):
    env.write_report(head(env.sha) + "# Spec coverage\nFeature A")
    assert env.run_check().returncode == 0


def test_specs_path_ref_matched_by_path(env):
    env.set_specs('specs: [".planning/specs/s.md"]')
    env.write_report(head(env.sha) + "## Spec coverage\n\n.planning/specs/s.md fully\n")
    res = env.run_check()
    assert res.returncode == 0, res.stdout


def test_specs_path_ref_not_matched_by_heading(env):
    env.set_specs('specs: [".planning/specs/s.md"]')
    env.spec_fail(".planning/specs/s.md")


def test_specs_no_report(env):
    os.remove(env.report)
    res = env.run_check()
    assert "FAIL specs: no report" in res.stdout


def test_untouched_passes(kept):
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "ok tests-kept:" in res.stdout
    assert "regression" not in res.stdout


def test_deleted_test_file(kept):
    kept.on_branch(delete=["tests/test_a.py"])
    res = kept.assert_fail("tests-kept")
    assert "tests/test_a.py (deleted test)" in res.stdout


def test_deleted_non_test_file_ok(kept):
    kept.on_branch(delete=["src/a.py"])
    assert kept.run_check().returncode == 0


def test_deleted_test_exempt(kept):
    kept.write_pkg('tests_may_change: ["tests/test_a.py", "tests/old.*"]\n')
    kept.on_branch(delete=["tests/test_a.py"])
    res = kept.run_check()
    assert res.returncode == 0, res.stdout


def test_skip_marker_added(kept):
    kept.on_branch(files=[("src/a.py", "x = 1\n" + "@pytest.mark.skip\n")])
    res = kept.assert_fail("tests-kept")
    assert "src/a.py:2 (skip marker)" in res.stdout


@pytest.mark.parametrize(
    "marker",
    [
        "@pytest.mark.xfail",
        "pytest.skip(",
        "@unittest.skip",
        "self.skipTest(",
        "it.skip(",
        "test.skip(",
        "describe.skip(",
        "xit(",
        "xdescribe(",
        "t.skip(",
        "@Disabled",
        "#[ignore]",
        "x.only(",
    ],
)
def test_each_skip_marker(kept, marker):
    kept.on_branch(files=[("src/a.py", f"y\n{marker}\n")])
    kept.assert_fail("tests-kept")


def test_skip_lookalikes_ok(kept):
    kept.on_branch(files=[("src/a.py", "exit(1)\ngit.skip(1)\nskip = 1\n")])
    assert kept.run_check().returncode == 0


def test_assertions_removed(kept):
    kept.on_branch(files=[("tests/test_a.py", "def test_a():\n    assert 1\n")])
    res = kept.assert_fail("tests-kept")
    assert "tests/test_a.py (assertions removed: 1, added: 0)" in res.stdout


def test_assertions_moved_ok(kept):
    kept.on_branch(files=[("tests/test_a.py", "def test_a():\n    assert 1\n    assert 3\n    assert 4\n")])
    assert kept.run_check().returncode == 0


def test_assertions_removed_in_non_test_file_ignored(kept):
    kept.on_branch(files=[("src/a.py", "assert x\n")])
    kept.on_branch(files=[("src/a.py", "x = 2\n")])
    assert kept.run_check().returncode == 0


def test_assertions_removed_exempt(kept):
    kept.write_pkg('tests_may_change: ["tests/**"]\n')
    kept.on_branch(files=[("tests/test_a.py", "def test_a():\n    pass\n")])
    assert kept.run_check().returncode == 0


def test_regression_pass(kept):
    kept.reg("grep -q fixed src/a.py && grep -q good tests/new.txt")
    kept.on_branch(files=[("src/a.py", "fixed\n"), ("tests/new.txt", "good\n")])
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "ok regression: C1: fails on base, passes on head" in res.stdout


def test_regression_passes_on_base(kept):
    kept.reg("true")
    res = kept.assert_fail("regression")
    assert "C1: passes on base" in res.stdout


def test_regression_fails_on_head(kept):
    kept.reg("false")
    res = kept.assert_fail("regression")
    assert "C1: fails on head" in res.stdout


def test_regression_uses_branch_tests_on_base(kept):
    kept.reg("grep -q good tests/new.txt")
    kept.on_branch(files=[("tests/new.txt", "good\n")])
    res = kept.assert_fail("regression")
    assert "passes on base" in res.stdout


def test_regression_cleans_temp_dirs(kept):
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "regression-*")))
    kept.reg("false")
    kept.run_check()
    assert set(glob.glob(os.path.join(tempfile.gettempdir(), "regression-*"))) == before


def test_baseline_ok(kept):
    kept.write_pkg("refactor:\n  metric: top-level entries\n  measure: 'ls | wc -l'\n  direction: higher\n")
    res = kept.run_check()
    assert res.returncode == 0, res.stdout
    assert "ok baseline: " in res.stdout and "(higher is better)" in res.stdout
    assert res.stdout.index("ok tests-kept") < res.stdout.index("ok baseline") < res.stdout.index("ok owned")


def test_baseline_metric_not_improved(kept):
    kept.write_pkg("refactor:\n  metric: lines\n  measure: 'echo 4'\n")
    res = kept.assert_fail("baseline")
    assert "lines: 4 -> 4 (lower is better)" in res.stdout
    assert "not ready" in res.stdout


def test_no_baseline_line_without_refactor(env):
    assert "baseline" not in env.run_check().stdout


def test_executor_brief_leaves_ready_to_code():
    """The brief and the check must agree: the worker stops, its session writes `ready`, and the check takes it."""
    fragment = os.path.join(HELPERS_DIR, "..", "skills", "deliver-task", "fragments", "implementation.md")
    with open(fragment, encoding="utf-8") as fh:
        text = fh.read()
    assert "orch_report" in text
    assert '`outcome: "ready"`' not in text
    assert "`head_sha`" not in text
    ok, detail = check_report.check_result(
        {"id": "T1", "report": "r.md"},
        "Work done.\n",
        {"kind": "implementation", "outcome": "ready", "head_sha": "0123456"},
        None,
    )
    assert ok, detail


# ---- --staged: the correctness floor on the Orchestrator's staged change (fast track) ----


class StagedEnv:
    """main carries src/a.py and a test; the package owns both; changes are staged, not committed."""

    def __init__(self, tmp):
        self.repo = make_repo(tmp)
        write(os.path.join(self.repo, "src", "a.py"), "x = 1\n")
        write(os.path.join(self.repo, "tests", "test_a.py"), "def test_a():\n    assert 1\n")
        commit_all(self.repo, "base")
        self.bin = os.path.join(tmp, "bin")
        for name, body in (("crapper", "echo '{:entries []}' > .metrics/crap.edn"), ("dryer", "echo '{:candidates []}' > .metrics/dry.edn")):
            path = os.path.join(self.bin, name)
            write(path, f"#!/bin/sh\nmkdir -p .metrics\n{body}\n")
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        self.pkg()

    def pkg(self, checks='["true"]', regression=None):
        text = BASE_PKG.format(id="T1", report="unused.md").replace('checks: ["true"]', f"checks: {checks}")
        if regression:
            text = text.replace('evidence: "make test"}', f'evidence: "make test", regression_test: {regression!r}}}')
        write_package(self.repo, "T1", text=text)

    def stage(self, path, text=None):
        full = os.path.join(self.repo, path)
        if text is None:
            os.remove(full)
        else:
            write(full, text)
        git(self.repo, "add", "-A", "--", path)

    def run(self, *extra):
        path = self.bin + os.pathsep + os.environ["PATH"]
        return run_script("check_report.py", self.repo, "T1", "--staged", *extra, env={"PATH": path})

    def tree(self):
        return git(self.repo, "write-tree").stdout.strip()

    def record(self):
        return checks_record.load(self.repo, "fast-track")


@pytest.fixture
def staged(tmp_path):
    return StagedEnv(str(tmp_path))


def test_staged_pass_records_a_gate_for_the_tree(staged):
    staged.stage("src/a.py", "x = 2\n")
    res = staged.run()
    assert res.returncode == 0, res.stdout + res.stderr
    for name in ("tests-kept", "owned", "secrets", "battery"):
        assert f"ok {name}:" in res.stdout
    assert res.stdout.splitlines()[-1] == "check_report: staged change passes"
    record = staged.record()
    assert record["gate"] == {"commit": staged.tree(), "result": "PASS", "findings": []}
    assert record["metrics"]["commit"] == staged.tree()


def test_staged_change_outside_the_package_fails(staged):
    staged.stage("README.md", "changed\n")
    res = staged.run()
    assert res.returncode == 1
    assert "FAIL owned: outside contract: README.md" in res.stdout
    assert res.stdout.splitlines()[-1] == "check_report: staged change fails (1 failed)"
    assert staged.record()["gate"]["result"] == "FAIL"
    assert staged.record()["gate"]["commit"] == staged.tree()


def test_staged_deleted_test_fails(staged):
    staged.stage("tests/test_a.py")
    assert "FAIL tests-kept: tests/test_a.py (deleted test)" in staged.run().stdout


def test_staged_secret_fails(staged):
    staged.stage("src/a.py", "key = 'AKIA" + "ABCDEFGHIJKLMNOP'\n")
    assert "FAIL secrets: possible secret at src/a.py:1" in staged.run().stdout


def test_staged_red_battery_fails(staged):
    staged.pkg(checks='["true", "exit 3"]')
    staged.stage("src/a.py", "x = 2\n")
    res = staged.run()
    assert res.returncode == 1
    assert "FAIL battery: `exit 3` exits 3" in res.stdout


def test_staged_battery_runs_on_the_staged_tree_not_the_working_tree(staged):
    staged.pkg(checks='["grep -q staged src/a.py"]')
    staged.stage("src/a.py", "staged = 1\n")
    write(os.path.join(staged.repo, "src", "a.py"), "unstaged = 1\n")
    assert staged.run().returncode == 0


def test_staged_regression_test_must_fail_on_head_and_pass_staged(staged):
    staged.pkg(regression="grep -q fixed src/a.py")
    staged.stage("src/a.py", "fixed = 1\n")
    res = staged.run()
    assert res.returncode == 0, res.stdout
    assert "ok regression: C1: fails on base, passes on head" in res.stdout


def test_staged_regression_test_that_already_passes_fails(staged):
    staged.pkg(regression="true")
    staged.stage("src/a.py", "x = 2\n")
    assert "FAIL regression: C1: passes on base, should fail" in staged.run().stdout


def test_staged_metrics_never_fail_the_gate(staged):
    os.remove(os.path.join(staged.bin, "crapper"))
    if shutil.which("crapper", path=os.environ["PATH"]):
        pytest.skip("a real crapper is installed")
    staged.stage("src/a.py", "x = 2\n")
    res = staged.run()
    assert res.returncode == 0
    assert "note metrics: not measured: crapper is not installed" in res.stdout


def test_staged_nothing_staged(staged):
    res = staged.run()
    assert res.returncode == 2
    assert res.stdout == "check_report: nothing staged\n"
    assert staged.record() == {}


def test_staged_moves_no_ref(staged):
    staged.stage("src/a.py", "x = 2\n")
    before = git(staged.repo, "for-each-ref").stdout
    head = git(staged.repo, "rev-parse", "HEAD").stdout.strip()
    staged.run()
    assert git(staged.repo, "for-each-ref").stdout == before
    assert git(staged.repo, "rev-parse", "HEAD").stdout.strip() == head


def test_staged_refuses_handoff_flags(staged):
    assert staged.run("--re-review").returncode == 2


def test_staged_refuses_a_package_that_is_not_low_risk(staged):
    text = BASE_PKG.format(id="T1", report="unused.md").replace("risk: LOW", "risk: MEDIUM")
    write_package(staged.repo, "T1", text=text)
    staged.stage("src/a.py", "x = 2\n")
    res = staged.run()
    assert res.returncode == 2
    assert "check_report: package T1 is on the medium-risk route; the fast track takes only low-risk work" in res.stdout
    assert staged.record() == {}


def test_staged_refactor_package_checks_its_metric(staged):
    text = BASE_PKG.format(id="T1", report="unused.md") + "refactor:\n  metric: lines\n  measure: 'echo 4'\n"
    write_package(staged.repo, "T1", text=text)
    staged.stage("src/a.py", "x = 2\n")
    res = staged.run()
    assert res.returncode == 1
    assert "FAIL baseline:" in res.stdout and "lines: 4 -> 4 (lower is better)" in res.stdout


def test_staged_metrics_run_on_the_gated_tree(staged):
    staged.stage("src/a.py", "x = 2\n")
    staged.run()
    assert staged.record()["metrics"]["commit"] == staged.record()["gate"]["commit"]


def test_a_crash_in_metrics_is_a_note_not_a_failure(env, monkeypatch):
    def boom(*_a, **_k):
        raise OSError("disk gone")

    monkeypatch.setattr(check_report.check_metrics, "_measure", boom)
    monkeypatch.setattr(check_report, "check_agent", lambda _n: (True, "idle"))
    monkeypatch.setenv("PATH", env.bin + os.pathsep + os.environ["PATH"])
    assert check_report.main([env.repo, "T1", "--no-agent"]) == 0
    assert checks_record.load(env.repo, "T1")["metrics"] == {
        "commit": git(env.repo, "rev-parse", "pkg/T1").stdout.strip(),
        "result": "UNMEASURED",
        "findings": ["disk gone"],
    }


def test_metrics_run_before_the_pass_is_recorded(staged, monkeypatch):
    seen = {}

    def spy(repo, *_a):
        seen["gate"] = checks_record.load(repo, "fast-track").get("gate")
        return "MEASURED", []

    monkeypatch.setattr(check_report.check_metrics, "measure_staged", spy)
    staged.stage("src/a.py", "x = 2\n")
    assert check_report.main([staged.repo, "T1", "--staged"]) == 0
    assert seen["gate"] is None
    assert staged.record()["gate"]["result"] == "PASS"
