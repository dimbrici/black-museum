import json
import os
import re
import signal
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import checks_record
import package_file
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

AUTH = "## Merge authorized\n\nscope: pkg/T1 -> main\n"


class Env:
    def __init__(self, tmp):
        self.tmp = str(tmp)
        self.repo = make_repo(self.tmp)
        self.report = os.path.join(self.tmp, "T1-report.md")

    def write_pkg(self, checks='["true"]'):
        text = BASE_PKG.format(id="T1", report=self.report).replace('checks: ["true"]', f"checks: {checks}")
        write_package(self.repo, "T1", text=text)

    def ledger(self, text):
        write(os.path.join(self.repo, ".planning", "ledger", "T1.md"), "# T1\n\n" + text)

    def record(self, kind, **fields):
        head = checks_record.branch_head(self.repo, "pkg/T1")
        fields = fields or ({"result": "PASS"} if kind == "review" else {})
        checks_record.record(self.repo, "T1", kind, commit=head, **fields)

    def run_merge(self, *flags):
        return run_script("merge_package.py", self.repo, "T1", *flags)

    def head(self):
        return git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def status(self):
        return git(self.repo, "status", "--porcelain", "--", ".", ":(exclude).planning").stdout

    def assert_refused(self, code, text):
        before = self.head()
        res = self.run_merge()
        assert res.returncode == code, res.stdout + res.stderr
        assert text in res.stderr
        assert self.head() == before
        assert self.status() == ""
        return res


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    git(e.repo, "checkout", "-q", "-b", "pkg/T1")
    write(os.path.join(e.repo, "src", "a.py"), "x = 1\n")
    commit_all(e.repo)
    git(e.repo, "checkout", "-q", "main")
    e.write_pkg()
    e.ledger("## ACCEPTED\n\nreviewed\n\n" + AUTH)
    e.record("handoff")
    return e


def test_check_that_writes_a_file_before_the_merge_is_refused(env):
    env.write_pkg(checks='["touch stray.txt"]')
    res = env.run_merge()
    assert res.returncode == 3, res.stdout + res.stderr
    assert "checks changed the tree" in res.stderr
    assert git(env.repo, "log", "-1", "--format=%s").stdout.strip() == "init"


def test_check_that_edits_a_file_after_the_merge_is_refused(env):
    env.write_pkg(checks='["test ! -f src/a.py || echo changed >> README.md"]')
    before = env.head()
    res = env.run_merge()
    assert res.returncode == 3, res.stdout + res.stderr
    assert "checks changed the tree" in res.stderr
    assert env.head() == before
    assert not os.path.exists(os.path.join(env.repo, ".git", "MERGE_HEAD"))


def test_ledger_and_package_files_do_not_count_as_dirty(env):
    assert "?? .planning/" in git(env.repo, "status", "--porcelain").stdout
    assert env.run_merge().returncode == 0


def test_clean_merge(env):
    res = env.run_merge()
    assert res.returncode == 0, res.stderr
    assert re.search(r"MERGED: T1 COMMIT=[0-9a-f]{40}", res.stdout)
    assert res.stdout.split("COMMIT=")[1].strip() == env.head()
    assert os.path.isfile(os.path.join(env.repo, "src", "a.py"))
    msg = git(env.repo, "log", "-1", "--format=%s").stdout.strip()
    assert msg == "merge(T1): pkg/T1 into main"
    assert len(git(env.repo, "rev-list", "--parents", "-1", "HEAD").stdout.split()) == 3
    assert git(env.repo, "branch", "--list", "pkg/T1").stdout.strip() == "pkg/T1"


def test_awaiting_integration_state_ok(env):
    env.ledger("## ACCEPTED\n\nx\n\n## AWAITING_INTEGRATION - queued\n\n" + AUTH)
    assert env.run_merge().returncode == 0


def test_no_ledger_file(env):
    os.remove(os.path.join(env.repo, ".planning", "ledger", "T1.md"))
    env.assert_refused(3, "not authorized")


def test_wrong_state(env):
    for state in ("IMPLEMENTING", "REVIEWING", "BLOCKED"):
        env.ledger(f"## {state}\n\nx\n\n" + AUTH)
        env.assert_refused(3, "not authorized")


def test_last_state_wins(env):
    env.ledger("## ACCEPTED\n\nx\n\n" + AUTH + "\n## BLOCKED — why\n\nx\n")
    env.assert_refused(3, "not authorized")


def test_no_merge_authorized_section(env):
    env.ledger("## ACCEPTED\n\nx\n")
    env.assert_refused(3, "not authorized")


def test_scope_mismatch(env):
    env.ledger("## ACCEPTED\n\nx\n\n## Merge authorized\n\nscope: pkg/T1 -> develop\n")
    env.assert_refused(3, "not authorized")
    env.ledger("## ACCEPTED\n\nx\n\n## Merge authorized\n\nscope: pkg/T2 -> main\n")
    env.assert_refused(3, "not authorized")


def test_an_approval_for_a_commit_does_not_cover_later_code(env):
    approved = git(env.repo, "rev-parse", "pkg/T1").stdout.strip()
    env.ledger("## ACCEPTED\n\nx\n\n" + AUTH + f"commit: {approved}\n")
    assert (status_of(env)["authorized"], status_of(env)["lapsed"]) == (True, False)
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "src", "a.py"), "changed = 1\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    env.record("handoff")
    assert (status_of(env)["authorized"], status_of(env)["lapsed"]) == (False, True)
    env.assert_refused(3, f"approved at {approved[:7]}")
    env.ledger("## ACCEPTED\n\nx\n\n" + AUTH + f"commit: {approved}\n\n" + AUTH)
    assert env.run_merge().returncode == 0


def test_authorization_text_in_non_heading_does_not_count(env):
    env.ledger("## ACCEPTED\n\nMerge authorized\nscope: pkg/T1 -> main\n")
    env.assert_refused(3, "not authorized")


def test_already_integrated(env):
    env.ledger("## INTEGRATED\n\ndone\n")
    res = env.run_merge()
    assert res.returncode == 0
    assert "already integrated" in res.stdout
    assert not os.path.exists(os.path.join(env.repo, "src", "a.py"))


def test_dirty_tree(env):
    write(os.path.join(env.repo, "README.md"), "dirty\n")
    before = env.head()
    res = env.run_merge()
    assert res.returncode == 3
    assert "not clean" in res.stderr
    assert env.head() == before


def test_untracked_counts_as_dirty(env):
    write(os.path.join(env.repo, "junk.txt"), "x")
    assert env.run_merge().returncode == 3


def test_wrong_current_branch(env):
    git(env.repo, "checkout", "-q", "-b", "other")
    before = env.head()
    res = env.run_merge()
    assert res.returncode == 3
    assert "on branch other" in res.stderr
    assert env.head() == before


def test_unowned_file_in_delta(env):
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "other", "z.py"), "1\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    env.record("handoff")
    env.assert_refused(3, "other/z.py")
    assert not os.path.exists(os.path.join(env.repo, "src", "a.py"))


def own_all_of_src(env):
    write_package(env.repo, "T1", text=BASE_PKG.format(id="T1", report=env.report).replace("src/a.py", "src/"))


def test_a_file_moved_out_of_a_folder_that_is_not_owned(env):
    own_all_of_src(env)
    policy = os.path.join(env.repo, "legal", "POLICY.txt")
    write(policy, "one\ntwo\nthree\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "pkg/T1")
    git(env.repo, "merge", "-q", "--no-edit", "main")
    git(env.repo, "mv", "legal/POLICY.txt", "src/POLICY.txt")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    env.record("handoff")
    env.assert_refused(3, "files outside the package contract: legal/POLICY.txt")
    assert os.path.exists(policy)


def test_an_owned_file_name_with_an_accent_merges(env):
    own_all_of_src(env)
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "src", "café.py"), "1\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    env.record("handoff")
    assert env.run_merge().returncode == 0


def test_protected_file_in_delta(env):
    text = BASE_PKG.format(id="T1", report=env.report) + "protected_paths: [src/a.py]\n"
    write_package(env.repo, "T1", text=text)
    env.assert_refused(3, "src/a.py")


def test_conflict_aborts_and_leaves_tree_clean(env):
    write(os.path.join(env.repo, "src", "a.py"), "x = 2\n")
    main_head = commit_all(env.repo)
    res = env.run_merge()
    assert res.returncode == 4
    assert "CONFLICT T1: src/a.py -- hand back to the executor" in res.stderr
    assert env.head() == main_head
    assert env.status() == ""
    assert not os.path.exists(os.path.join(env.repo, ".git", "MERGE_HEAD"))


def test_post_merge_regression_aborts(env):
    env.write_pkg(checks="[\"! grep -q 'x = 1' src/a.py 2>/dev/null\"]")
    before = env.head()
    res = env.run_merge()
    assert res.returncode == 5, res.stderr
    assert "grep" in res.stderr
    assert env.head() == before
    assert env.status() == ""
    assert not os.path.exists(os.path.join(env.repo, "src", "a.py"))


def test_failing_before_and_after_is_a_warning(env):
    env.write_pkg(checks='["false"]')
    res = env.run_merge()
    assert res.returncode == 0, res.stderr
    assert "warning" in res.stderr
    assert "MERGED: T1" in res.stdout


def test_fixed_by_merge_is_not_a_block(env):
    env.write_pkg(checks='["test -f src/a.py"]')
    assert env.run_merge().returncode == 0


def test_dry_run_changes_nothing(env):
    marker = os.path.join(env.tmp, "ran")
    env.write_pkg(checks=f'["touch {marker}"]')
    before = env.head()
    res = env.run_merge("--dry-run")
    assert res.returncode == 0, res.stderr
    assert "dry run" in res.stdout
    assert env.head() == before
    assert env.status() == ""
    assert not os.path.exists(marker)
    assert not os.path.exists(os.path.join(env.repo, "src", "a.py"))


def test_dry_run_still_refuses_unauthorized(env):
    env.ledger("## REVIEWING\n\nx\n")
    res = env.run_merge("--dry-run")
    assert res.returncode == 3


def test_usage_and_package_errors(env):
    assert run_script("merge_package.py").returncode == 2
    assert run_script("merge_package.py", env.repo, "T9").returncode == 2


def test_no_recorded_handoff_check_is_refused(env):
    os.remove(checks_record.path(env.repo, "T1"))
    env.assert_refused(3, "no handoff check recorded")


def test_handoff_check_is_stale_after_a_new_commit(env):
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "src", "a.py"), "x = 2\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    env.assert_refused(3, "no handoff check recorded")


def test_ledger_text_cannot_stand_in_for_the_check(env):
    os.remove(checks_record.path(env.repo, "T1"))
    env.ledger("## ACCEPTED\n\nhandoff check: ready\nreview: PASS\n\n" + AUTH)
    env.assert_refused(3, "no handoff check recorded")


def medium(env):
    env.write_pkg()
    path = os.path.join(env.repo, ".planning", "ledger", "T1.package.yaml")
    with open(path) as handle:
        text = handle.read().replace("risk: LOW", "risk: MEDIUM")
    write(path, text)


def lower_the_route(env):
    """A route below the package's own risk, which choose_route refuses."""
    medium(env)
    path = os.path.join(env.repo, ".planning", "ledger", "T1.package.yaml")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("route: low-risk\n")


def test_medium_risk_needs_a_review_pass(env):
    medium(env)
    env.assert_refused(3, "no PASS review is recorded")


def test_medium_risk_refuses_a_failed_review(env):
    medium(env)
    env.record("review", result="FAIL")
    env.assert_refused(3, "no PASS review is recorded")


def test_medium_risk_merges_with_a_review_pass(env):
    medium(env)
    env.record("review")
    assert env.run_merge().returncode == 0


def test_recorded_metrics_do_not_ask_for_a_review(env):
    checks_record.record(env.repo, "T1", "metrics", commit="abc", result="MEASURED", findings=["x"])
    assert env.run_merge("--dry-run").returncode == 0


def test_unknown_route_refuses(env):
    lower_the_route(env)
    env.assert_refused(3, "cannot tell the route")


def test_dry_run_checks_the_gate_too(env):
    os.remove(checks_record.path(env.repo, "T1"))
    assert env.run_merge("--dry-run").returncode == 3


CACHE = "mkdir -p tests/__pycache__ && touch tests/__pycache__/a.pyc"


def prepare(env):
    res = run_script("prepare_worktree.py", env.repo, "T1")
    assert res.returncode == 0, res.stdout + res.stderr


def merge_head(env):
    return os.path.exists(os.path.join(env.repo, ".git", "MERGE_HEAD"))


@pytest.fixture
def slow_merge(env):
    """A merge whose check is running on the merged tree, with the check's process id."""
    pid_file = os.path.join(env.tmp, "check.pid")
    env.write_pkg(checks='["test ! -f src/a.py || { echo $$ > ../check.pid; sleep 30; }"]')
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HELPERS_DIR, "merge_package.py"), env.repo, "T1"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    deadline = time.time() + 20
    while not (check_pid := read_pid(pid_file)):
        assert proc.poll() is None and time.time() < deadline, "the check never ran on the merged tree"
        time.sleep(0.02)
    proc.check_pid = check_pid
    yield proc
    proc.kill()
    proc.communicate()
    if is_running(proc.check_pid):
        os.kill(proc.check_pid, signal.SIGKILL)


def read_pid(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return int(fh.read())
    except (OSError, ValueError):
        return None


def is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def kill_and_go_on(env, proc):
    proc.kill()
    proc.wait()
    assert merge_head(env)
    env.write_pkg()


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_merge_that_is_stopped_leaves_main_as_it_was(env, slow_merge, sig):
    before = env.head()
    slow_merge.send_signal(sig)
    _, err = slow_merge.communicate(timeout=4)  # pi kills for good after 5 seconds
    assert slow_merge.returncode == 3, err
    assert "stopped before it was done" in err
    assert (env.head(), env.status(), merge_head(env)) == (before, "", False)
    assert not is_running(slow_merge.check_pid)


def test_a_merge_that_was_killed_is_undone_by_the_next_one(env, slow_merge):
    kill_and_go_on(env, slow_merge)
    res = env.run_merge()
    assert res.returncode == 0, res.stdout + res.stderr
    assert "undid the merge of T1 that was cut off" in res.stderr


@pytest.mark.parametrize("staged", [True, False])
def test_work_added_after_a_killed_merge_is_not_thrown_away(env, slow_merge, staged):
    kill_and_go_on(env, slow_merge)
    write(os.path.join(env.repo, "mine.txt"), "mine\n")
    if staged:
        git(env.repo, "add", "mine.txt")
    res = env.run_merge()
    assert res.returncode == 3
    assert "the merge of T1 was cut off" in res.stderr
    assert merge_head(env)
    assert os.path.exists(os.path.join(env.repo, "mine.txt"))


def test_a_merge_that_still_runs_is_not_undone_by_another(env, slow_merge):
    res = env.run_merge()
    assert res.returncode == 3
    assert "another merge is running" in res.stderr
    assert merge_head(env)
    assert slow_merge.poll() is None


def test_a_merge_the_human_started_is_left_alone(env):
    git(env.repo, "merge", "--no-ff", "--no-commit", "pkg/T1")
    res = env.run_merge()
    assert res.returncode == 3
    assert "main tree is not clean" in res.stderr
    assert merge_head(env)


def test_a_withdrawn_approval_does_not_count(env):
    withdrawn = "## ACCEPTED\n\nx\n\n" + AUTH + "\n## Merge withdrawn\n\nSupersedes: Merge authorized\n\nstop\n"
    env.ledger(withdrawn)
    assert status_of(env)["authorized"] is False
    env.assert_refused(3, "not authorized")
    env.ledger(withdrawn + "\n" + AUTH)
    assert status_of(env)["authorized"] is True


def test_python_cache_left_by_the_checks_does_not_block_the_merge(env):
    env.write_pkg(checks=f'["{CACHE}"]')
    prepare(env)
    res = env.run_merge()
    assert res.returncode == 0, res.stdout + res.stderr
    assert "__pycache__" not in git(env.repo, "ls-files").stdout


def test_python_cache_already_in_the_main_tree_does_not_block_the_merge(env):
    prepare(env)
    write(os.path.join(env.repo, "src", "__pycache__", "a.pyc"), "x")
    assert env.run_merge().returncode == 0


def status_of(env):
    res = env.run_merge("--status")
    assert res.returncode == 0, res.stdout + res.stderr
    return json.loads(res.stdout)


def test_status_reports_what_the_merge_would_check_and_changes_nothing(env):
    before = env.head()
    got = status_of(env)
    assert got == {
        "state": "ACCEPTED",
        "authorized": True,
        "lapsed": False,
        "scope": "pkg/T1 -> main",
        "head": checks_record.branch_head(env.repo, "pkg/T1"),
        "missing": None,
        "merged": None,
        "review": None,
        "route": "low-risk",
        "reason": got["reason"],
        "report": env.report,
        "replaced_by": None,
        "replaces": [],
    }
    assert env.head() == before


def test_a_replaced_package_is_not_merged(env):
    before = env.head()
    write_package(env.repo, "T2", text=BASE_PKG.format(id="T2", report="r.md") + "replaces: T1\n")
    assert status_of(env)["replaced_by"] == "T2"
    res = run_script("merge_package.py", env.repo, "T1")
    assert res.returncode == 3
    assert "T1 was replaced by T2" in res.stdout + res.stderr
    assert env.head() == before


def test_status_names_every_package_it_replaces_newest_first(env):
    for new, old in (("T1", "T0"), ("T2", "T1"), ("T3", "T2")):
        write_package(env.repo, new, text=BASE_PKG.format(id=new, report="r.md") + f"replaces: {old}\n")
    assert package_file.replaces(env.repo, "T3") == ["T2", "T1", "T0"]
    assert status_of(env)["replaces"] == ["T0"]


def test_status_of_a_package_without_a_ledger_file_or_records(env):
    os.remove(os.path.join(env.repo, ".planning", "ledger", "T1.md"))
    os.remove(checks_record.path(env.repo, "T1"))
    got = status_of(env)
    assert (got["state"], got["authorized"], got["missing"]) == (None, False, "handoff")


def test_status_ignores_a_review_of_an_older_commit(env):
    env.record("review")
    assert status_of(env)["review"] == "PASS"
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "src", "a.py"), "x = 2\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    got = status_of(env)
    assert (got["missing"], got["review"]) == ("handoff", None)


def test_status_names_the_missing_review_the_merge_would_refuse(env):
    medium(env)
    assert status_of(env)["missing"] == "review"
    env.record("review", result="FAIL")
    assert status_of(env)["missing"] == "review"
    env.record("review")
    assert status_of(env)["missing"] is None


def test_status_names_an_unknown_route(env):
    lower_the_route(env)
    assert status_of(env)["missing"] == "route"


def test_status_finds_a_merge_that_was_never_recorded(env):
    assert env.run_merge().returncode == 0
    assert status_of(env)["merged"] == env.head()


def test_status_does_not_take_a_branch_with_new_work_for_merged(env):
    assert env.run_merge().returncode == 0
    git(env.repo, "checkout", "-q", "pkg/T1")
    write(os.path.join(env.repo, "src", "a.py"), "x = 3\n")
    commit_all(env.repo)
    git(env.repo, "checkout", "-q", "main")
    assert status_of(env)["merged"] is None


def test_a_raised_low_risk_package_needs_a_review_pass(env):
    env.record("raised", route="medium-risk", why=["touches: src/a.py"])
    env.assert_refused(3, "route is medium-risk (raised from low-risk by touches: src/a.py) and no PASS review")
    got = status_of(env)
    assert (got["route"], got["missing"]) == ("medium-risk", "review")
    env.record("review")
    assert env.run_merge().returncode == 0
