"""Property tests for the rules in docs/SPEC.md.

Each test checks one rule of the spec over many cases, and works out the expected
answer from the rule's sentence in its own simple way.  No test asks the code under
test for the expected answer.
"""

import contextlib
import io
import itertools
import json
import os
import random
import shutil
import signal
import sys
import tempfile

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pkgtest import commit_all, git, make_repo, write

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import build_brief
import change_checks
import check_family
import check_report
import checks_record
import choose_route
import merge_package
import open_package
import package_file
import review_cases
import risk_answers


def _write_pkg(repo, pkg_id="T1", **over):
    """Write a valid package file under .planning/ledger and return its path."""
    data = {
        "id": pkg_id,
        "objective": "do the thing",
        "risk": "LOW",
        "base": "main",
        "branch": f"pkg/{pkg_id}",
        "owned_paths": ["src/a.py"],
        "specs_none": "none",
        "contract": [{"id": "C1", "claim": "a works", "evidence": "make test"}],
        "checks": ["true"],
        "report": "report.md",
    }
    data.update(over)
    path = os.path.join(repo, ".planning", "ledger", f"{pkg_id}.package.yaml")
    write(path, yaml.safe_dump(data, sort_keys=False))
    return path


def _quiet_merge(repo, *args):
    """merge_package.main in process, returning its exit code; quiet output."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            return merge_package.main([repo, *args])
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else 1


def _head(repo):
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def _branch_with_a(repo, pkg_id="T1", extra=None):
    """Make branch pkg/<id> from main adding src/a.py; return (base, head)."""
    base = _head(repo)
    git(repo, "checkout", "-q", "-b", f"pkg/{pkg_id}")
    write(os.path.join(repo, "src", "a.py"), "a\n")
    if extra:
        for rel, text in extra.items():
            write(os.path.join(repo, rel), text)
    head = commit_all(repo)
    git(repo, "checkout", "-q", "main")
    return base, head


# ---------------------------------------------------------------------------
# R1, R2, R3: the merge gate


def test_R1_R2_R3_merge_dry_run_over_all_gate_combinations():
    """R1 approval scope/commit, R2 hand-off at head, R3 review at head on medium/high."""
    approvals = ["none", "in advance", "for this commit", "for another commit",
                 "for another scope", "superseded"]
    handins = ["none", "this commit", "older commit"]
    reviews = ["none", "PASS at this commit", "PASS at an older commit",
               "FAIL at this commit", "FAIL at an older commit"]
    risks = {"low-risk": "LOW", "medium-risk": "MEDIUM", "high-risk": "HIGH"}
    tmp = tempfile.mkdtemp(prefix="spec-r123-")
    try:
        repo = make_repo(tmp)
        base, head = _branch_with_a(repo)
        ledger = os.path.join(repo, ".planning", "ledger", "T1.md")
        checks = os.path.join(repo, ".planning", "ledger", "T1.checks.json")
        approval_texts = {
            "none": "",
            "in advance": "## Merge authorized\nscope: pkg/T1 -> main\n",
            "for this commit": f"## Merge authorized\nscope: pkg/T1 -> main\ncommit: {head}\n",
            "for another commit": f"## Merge authorized\nscope: pkg/T1 -> main\ncommit: {base}\n",
            "for another scope": f"## Merge authorized\nscope: pkg/T1 -> other\ncommit: {head}\n",
            "superseded": (
                f"## Merge authorized\nscope: pkg/T1 -> main\ncommit: {head}\n\n"
                "## Note\nSupersedes: Merge authorized\n"
            ),
        }
        for approval, handin, review, route in itertools.product(approvals, handins, reviews, risks):
            risk = risks[route]
            _write_pkg(repo, risk=risk)
            write(ledger, f"# T1\n\n## ACCEPTED\n\n{approval_texts[approval]}")
            rec = {}
            if handin == "this commit":
                rec["handoff"] = {"commit": head, "notes": []}
            elif handin == "older commit":
                rec["handoff"] = {"commit": base, "notes": []}
            if review != "none":
                result = review.split()[0]
                at = "this commit" if review.endswith("this commit") else "older commit"
                rec["review"] = {"commit": head if at == "this commit" else base,
                                 "result": result, "failed": []}
            write(checks, json.dumps(rec))
            allowed = _quiet_merge(repo, "T1", "--dry-run") == 0
            approved = approval in ("in advance", "for this commit")
            handoff_ok = handin == "this commit"
            review_ok = route == "low-risk" or review == "PASS at this commit"
            expected = approved and handoff_ok and review_ok
            case = f"approval={approval!r}, handin={handin!r}, review={review!r}, route={route!r}"
            assert allowed == expected, f"{case}: merge allowed={allowed}, rule allows={expected}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R4: a verdict needs cases that bear it out


def test_R4_review_verdict_over_every_case_combination():
    """pass ok iff every contract row has a case and none fails; fail ok iff a case fails."""
    tmp = tempfile.mkdtemp(prefix="spec-r4-")
    try:
        repo = make_repo(tmp)
        _branch_with_a(repo)
        _write_pkg(
            repo,
            contract=[
                {"id": "C1", "claim": "a works", "evidence": "make test"},
                {"id": "C2", "claim": "b works", "evidence": "make test"},
            ],
        )
        pkg = package_file.load(package_file.find(repo, "T1"))
        review = os.path.join(tmp, "review.md")
        rows = ["C1", "C2"]
        choices = ["none", "passing", "failing", "not_tested"]
        for outcome in ("pass", "fail"):
            for picked in itertools.product(choices, repeat=len(rows)):
                cases = []
                for row, choice in zip(rows, picked):
                    if choice == "none":
                        continue
                    if choice == "not_tested":
                        cases.append({"claim": row, "quote": "do the thing",
                                      "not_tested": "read it", "at": "src/a.py:1"})
                    else:
                        run = "true" if choice == "passing" else "exit 1"
                        cases.append({"claim": row, "quote": "do the thing", "run": run})
                result = {"kind": "review", "outcome": outcome, "cases": cases}
                problems, failing = review_cases.judge(repo, pkg, review, result)
                has_case = {c["claim"] for c in cases} == set(rows)
                any_fail = any(c.get("run") == "exit 1" for c in cases)
                allowed = (has_case and not any_fail) if outcome == "pass" else any_fail
                case = f"outcome={outcome!r}, rows={picked!r}"
                assert (not problems) == allowed, (
                    f"{case}: problems={problems!r}, failing={len(failing)}; rule allows={allowed}"
                )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R5: only the promised files change


def _ref_glob(pattern, path):
    """Simple independent matcher: ** crosses /, * and ? do not."""
    memo = {}

    def walk(i, j):
        key = (i, j)
        if key in memo:
            return memo[key]
        if i == len(pattern):
            ans = j == len(path)
        elif pattern.startswith("**", i):
            ans = walk(i + 2, j) or (j < len(path) and walk(i, j + 1))
        elif pattern[i] == "*":
            ans = walk(i + 1, j) or (j < len(path) and path[j] != "/" and walk(i, j + 1))
        elif pattern[i] == "?":
            ans = j < len(path) and path[j] != "/" and walk(i + 1, j + 1)
        else:
            ans = j < len(path) and path[j] == pattern[i] and walk(i + 1, j + 1)
        memo[key] = ans
        return ans

    return walk(0, 0)


def _ref_owns(entries, path):
    for entry in entries:
        if entry.endswith("/"):
            if path.startswith(entry):
                return True
        elif "*" in entry or "?" in entry:
            if _ref_glob(entry, path):
                return True
        elif path == entry or path.startswith(entry + "/"):
            return True
    return False


def test_R5_owns_agrees_with_independent_answer_over_generated_cases():
    rng = random.Random(1701)
    tokens = ["src", "docs", "tests", "sub", "deep", "a.py", "b.txt", "x", "y.md", "one"]
    patterns = [
        "src/a.py", "src/", "src", "docs/x.md", "docs", "tests/t.py", "README.md",
        "src/*", "src/*.py", "*.py", "*.md", "*", "src/?.py", "src/sub/*",
        "src/**", "**", "**/a.py", "src/**/*.py", "**/*.md", "a?c/**", "?.py",
    ]
    for n in range(250):
        entry_count = rng.randint(1, 3)
        entries = []
        for _ in range(entry_count):
            if rng.random() < 0.6:
                entries.append(rng.choice(patterns))
            else:
                entry = "/".join(rng.choice(tokens) for _ in range(rng.randint(1, 3)))
                if rng.random() < 0.15:
                    entry += "/"
                entries.append(entry)
        path = "/".join(rng.choice(tokens) for _ in range(rng.randint(1, 4)))
        got = package_file.owns(entries, path)
        expected = _ref_owns(entries, path)
        assert got == expected, f"case {n}: entries={entries!r} path={path!r}: owns={got}, rule={expected}"


def test_R5_merge_dry_run_owned_and_protected_over_generated_file_sets():
    rng = random.Random(4242)
    universe = ["src/a.py", "src/b.txt", "src/sub/c.py", "docs/x.md", "tests/t.py", "other/y.py"]
    owned_choices = [["src/"], ["src/a.py"], ["src/**"], ["src/*.py", "docs/"], ["**/*.py"],
                     ["docs/", "src/"], ["src/a.py", "other/y.py"]]
    protected_choices = [[], ["src/a.py"], ["src/sub/"], ["docs/"], ["*.md"], ["src/**"]]
    tmp = tempfile.mkdtemp(prefix="spec-r5-")
    try:
        repo = make_repo(tmp)
        base = _head(repo)
        for n in range(24):
            size = rng.randint(1, len(universe))
            changed = sorted(rng.sample(universe, size))
            owned = rng.choice(owned_choices)
            protected = rng.choice(protected_choices)
            git(repo, "checkout", "-q", "-B", "pkg/T1", base)
            for rel in changed:
                write(os.path.join(repo, rel), f"content {n}\n")
            head = commit_all(repo)
            git(repo, "checkout", "-q", "main")
            _write_pkg(repo, owned_paths=owned, protected_paths=protected)
            write(os.path.join(repo, ".planning", "ledger", "T1.md"),
                  "# T1\n\n## ACCEPTED\n\n## Merge authorized\nscope: pkg/T1 -> main\n")
            write(os.path.join(repo, ".planning", "ledger", "T1.checks.json"),
                  json.dumps({"handoff": {"commit": head, "notes": []}}))
            allowed = _quiet_merge(repo, "T1", "--dry-run") == 0
            all_owned = all(_ref_owns(owned, f) for f in changed)
            none_protected = not any(_ref_owns(protected, f) for f in changed)
            expected = all_owned and none_protected
            case = f"changed={changed!r}, owned={owned!r}, protected={protected!r}"
            assert allowed == expected, f"{case}: allowed={allowed}, rule allows={expected}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R6: a failed merge leaves the target as it was


def test_R6_merge_outcomes_over_check_results_and_conflict():
    """Success iff no conflict and no check passed before fails after; failures leave base untouched."""
    results = ["pass->pass", "pass->fail", "fail->pass", "fail->fail"]
    commands = {
        "pass->pass": "true",
        "pass->fail": "test ! -e src/a.py",
        "fail->pass": "test -e src/a.py",
        "fail->fail": "false",
    }
    tmp = tempfile.mkdtemp(prefix="spec-r6-")
    try:
        repo = make_repo(tmp)
        write(os.path.join(repo, "shared.txt"), "base\n")
        base = commit_all(repo, "shared base")
        git(repo, "checkout", "-q", "-b", "pkg/T1")
        write(os.path.join(repo, "shared.txt"), "branch\n")
        write(os.path.join(repo, "src", "a.py"), "a\n")
        head = commit_all(repo, "branch work")
        git(repo, "checkout", "-q", "main")
        ledger = os.path.join(repo, ".planning", "ledger", "T1.md")
        checks = os.path.join(repo, ".planning", "ledger", "T1.checks.json")

        for c1, c2, conflict in itertools.product(results, results, [False, True]):
            git(repo, "reset", "--hard", "-q", base)
            if conflict:
                write(os.path.join(repo, "shared.txt"), "main\n")
                commit_all(repo, "main conflict")
            before = _head(repo)
            _write_pkg(repo, owned_paths=["src/a.py", "shared.txt"],
                       checks=[commands[c1], commands[c2]])
            write(ledger, f"# T1\n\n## ACCEPTED\n\n## Merge authorized\nscope: pkg/T1 -> main\ncommit: {head}\n")
            write(checks, json.dumps({"handoff": {"commit": head, "notes": []}}))
            saved = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
            try:
                code = _quiet_merge(repo, "T1")
            finally:
                for sig, handler in saved.items():
                    signal.signal(sig, handler)
            expected_ok = (not conflict) and c1 != "pass->fail" and c2 != "pass->fail"
            case = f"check1={c1}, check2={c2}, conflict={conflict}"
            if expected_ok:
                assert code == 0, f"{case}: expected success, got exit {code}"
                assert _head(repo) != before, f"{case}: merge said success but HEAD did not move"
            else:
                assert code != 0, f"{case}: expected failure, got exit 0"
                assert _head(repo) == before, f"{case}: failed merge moved HEAD"
                status = git(repo, "status", "--porcelain", "--", ".", ":(exclude).planning").stdout
                assert status.strip() == "", f"{case}: failed merge left tree dirty: {status!r}"
                merge_head = git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False)
                assert merge_head.returncode != 0, f"{case}: failed merge left MERGE_HEAD open"
        git(repo, "reset", "--hard", "-q", base)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R7: every check passes at the hand-in


def test_R7_battery_and_check_report_ready_over_three_commands():
    tmp = tempfile.mkdtemp(prefix="spec-r7-")
    try:
        repo = make_repo(tmp)
        _, head = _branch_with_a(repo)
        report = os.path.join(tmp, "T1.md")
        write(report, "done\n")
        write(report + ".result.json", json.dumps({"kind": "implementation", "outcome": "ready", "head_sha": head}))
        write(os.path.join(repo, ".planning", "orch", "roles", "checks.yaml"),
              "checks:\n  - use: battery\n    then: refuse\n")
        pass_cmd, fail_cmd = "true", "exit 1"
        for i, flags in enumerate(itertools.product([True, False], repeat=3)):
            cmds = [pass_cmd if f else fail_cmd for f in flags]
            pkg = package_file.load(_write_pkg(repo, checks=cmds, report=report))
            expected = all(flags)
            ok, detail = change_checks.check_battery(pkg, repo)
            case = f"commands={cmds!r} (case {i})"
            assert ok == expected, f"{case}: battery={ok} ({detail}), rule says {expected}"
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = check_report.main([repo, "T1", "--no-agent"])
            assert (code == 0) == expected, (
                f"{case}: check_report exit={code}, ready={code == 0}, rule says ready={expected}; output={out.getvalue()!r}"
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R8: the route never goes down


def test_R8_route_never_lower_over_generated_raises_and_replacements():
    simple = {name: {"answer": "yes", "quote": "add a"} for name in risk_answers.SIMPLE}
    no = {q.name: {"answer": "no"} for q in risk_answers.QUESTIONS} | simple
    request = {
        "objective": "do: the 'thing' #1",
        "risk_answers": no,
        "owned_paths": ["src/a.py"],
        "contract": [{"claim": "a works", "evidence": "make test"}],
        "checks": ["true"],
        "specs_none": "none",
    }
    routes = ["low-risk", "medium-risk", "high-risk"]
    rank = {route: i for i, route in enumerate(routes)}
    tmp = tempfile.mkdtemp(prefix="spec-r8-")
    try:
        repo = make_repo(tmp)
        for seed in (11, 29):
            rng = random.Random(seed)
            got = open_package.open_package(repo, request)
            cur = got["id"]
            pkg = package_file.load(package_file.find(repo, cur))
            route_now, _ = choose_route.current(repo, pkg)
            floor = rank["low-risk"]
            history = [f"{cur}:{route_now}"]
            for step in range(12):
                action = rng.choice(["raise", "raise", "replace"])
                case = f"seed={seed} step={step} action={action} history={history}"
                if action == "raise":
                    route = rng.choice(routes)
                    commit = _head(repo)
                    choose_route.raise_to(repo, pkg, route, ["probe"], commit)
                    floor = max(floor, rank[route])
                else:
                    extra = rng.choice([None, "low-risk", "medium-risk", "high-risk"])
                    req = {**request, "replaces": cur,
                           "objective": f"do: the 'thing' #{seed}-{step}"}
                    if extra:
                        req["route"] = extra
                        floor = max(floor, rank[extra])
                    got = open_package.open_package(repo, req)
                    cur = got["id"]
                pkg = package_file.load(package_file.find(repo, cur))
                route_now, _ = choose_route.current(repo, pkg)
                history.append(f"{cur}:{route_now}")
                assert rank[route_now] >= floor, (
                    f"{case}: now {route_now} is below a route already reached {routes[floor]}"
                )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R11: a high-risk plan names only paths and commands that exist


def test_R11_a_high_risk_brief_over_every_missing_part():
    tmp = tempfile.mkdtemp(prefix="spec-r11-")
    helpers = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    framework = os.path.dirname(helpers)
    try:
        repo = make_repo(tmp)
        write(os.path.join(repo, "src", "a.py"), "a\n")
        out = os.path.join(tmp, "brief.md")
        for owned, protected, check, test in itertools.product([True, False], repeat=4):
            row = {"id": "C1", "claim": "a works", "evidence": "make test",
                   "regression_test": "true" if test else "no-such-test a"}
            _write_pkg(repo, risk="HIGH", contract=[row],
                       owned_paths=["src/a.py" if owned else "gone/a.py"],
                       protected_paths=["src/a.py" if protected else "gone.py"],
                       checks=["true" if check else "no-such-program"])
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                code = build_brief.main([repo, "T1", "implementation", "--report", "report.md", "--out", out,
                                         "--roles-dir", os.path.join(framework, "roles"),
                                         "--skills-dir", os.path.join(framework, "skills")])
            case = f"owned={owned}, protected={protected}, check={check}, regression_test={test}"
            assert (code == 0) == (owned and protected and check and test), f"{case}: {err.getvalue()}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R12: high risk gets another model family


def test_R12_check_family_over_risk_raise_and_families():
    tmp = tempfile.mkdtemp(prefix="spec-r12-")
    try:
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, ".planning", "ledger"))
        models = os.path.join(tmp, "models.yaml")
        risks = ["LOW", "MEDIUM", "HIGH"]
        raised_routes = [None, "low-risk", "medium-risk", "high-risk"]
        executor_choices = [None, "fam-a"]
        reviewer_choices = [None, "fam-a", "fam-b"]
        for risk, raised, ex_fam, rev_fam in itertools.product(
                risks, raised_routes, executor_choices, reviewer_choices):
            _write_pkg(repo, risk=risk)
            if raised is None:
                if os.path.exists(checks_record.path(repo, "T1")):
                    os.remove(checks_record.path(repo, "T1"))
            else:
                checks_record.record(repo, "T1", "raised", route=raised, why=["probe"], commit="0" * 40)
            routes = {}
            if ex_fam is not None:
                routes["implementation"] = {"family": ex_fam}
            if rev_fam is not None:
                routes["reviewer"] = {"family": rev_fam}
            write(models, yaml.safe_dump(routes))
            high = risk == "HIGH" or raised == "high-risk"
            expected = (not high) or (ex_fam is not None and rev_fam is not None and ex_fam != rev_fam)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = check_family.main([models, repo, "T1"])
            case = f"risk={risk}, raised={raised}, executor={ex_fam}, reviewer={rev_fam}"
            assert (code == 0) == expected, (
                f"{case}: check_family exit={code}, accepts={code == 0}, rule accepts={expected};"
                f" stderr={err.getvalue()!r}"
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# R13: a package file is written once


def test_R13_replacement_leaves_existing_package_files_unchanged():
    simple = {name: {"answer": "yes", "quote": "add a"} for name in risk_answers.SIMPLE}
    no = {q.name: {"answer": "no"} for q in risk_answers.QUESTIONS} | simple
    request = {
        "objective": "do: the 'thing' #1",
        "risk_answers": no,
        "owned_paths": ["src/a.py"],
        "contract": [{"claim": "a works", "evidence": "make test"}],
        "checks": ["true"],
        "specs_none": "none",
    }
    rng = random.Random(808)
    owned_choices = [["src/a.py"], ["src/"], ["docs/"], ["src/a.py", "docs/"]]
    tmp = tempfile.mkdtemp(prefix="spec-r13-")
    try:
        repo = make_repo(tmp)
        got = open_package.open_package(repo, request)
        cur = got["id"]
        ledger_dir = os.path.join(repo, ".planning", "ledger")

        def snapshot():
            return {name: open(os.path.join(ledger_dir, name), "rb").read()
                    for name in sorted(os.listdir(ledger_dir)) if name.endswith(".package.yaml")}

        for n in range(12):
            before = snapshot()
            req = {**request, "replaces": cur,
                   "objective": f"do: the 'thing' #{n}",
                   "owned_paths": rng.choice(owned_choices)}
            got = open_package.open_package(repo, req)
            after = snapshot()
            for name, data in before.items():
                assert name in after, f"correction {n}: package file {name} disappeared"
                assert after[name] == data, (
                    f"correction {n}: package file {name} changed when {got['id']} replaced {cur}"
                )
            assert f"{got['id']}.package.yaml" in after, f"correction {n}: new package file missing"
            cur = got["id"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
