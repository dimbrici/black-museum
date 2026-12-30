"""Three general rules taken from earlier bugs, each tried over many cases.

A. A replacement keeps everything that bound the old package.
B. A worker is judged only on what that worker changed.
C. A refused or failed command changes nothing.

Each test collects every case that breaks its rule, so one failure shows them all.
"""

import contextlib
import io
import itertools
import os
import shutil
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pkgtest import commit_all, git, make_repo, write

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import change_checks
import check_baseline
import checks_record
import merge_package
import open_package
import package_file
import prepare_worktree
import review_cases
import risk_answers


@pytest.fixture
def repo():
    tmp = tempfile.mkdtemp(prefix="lesson-rules-")
    try:
        yield make_repo(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def request(**over):
    simple = {name: {"answer": "yes", "quote": "add a"} for name in risk_answers.SIMPLE}
    answers = {q.name: {"answer": "no"} for q in risk_answers.QUESTIONS} | simple
    return {
        "objective": "do the thing",
        "risk_answers": answers,
        "owned_paths": ["src/a.py"],
        "contract": [{"claim": "a works", "evidence": "make test"}],
        "checks": ["true"],
        "specs_none": "none",
        **over,
    }


def load(repo, pkg_id):
    return package_file.load(package_file.find(repo, pkg_id))


def quiet(call):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            return call()
        except SystemExit as exc:
            return exc.code


# --- A. a replacement keeps everything that bound the old package ------------------------

CARRIED = {
    "protected_paths": ["docs/keep.md"],
    "tests_may_change": ["tests/test_old.py"],
    "plan": "P1",
    "route": "medium-risk",
    "skills": ["code-factory"],
}
CHANGES = [
    {"objective": "do the thing, corrected"},
    {"owned_paths": ["src/a.py", "src/b.py"]},
    {"contract": [{"claim": "a works well", "evidence": "make test"}]},
    {"checks": ["true", "test 1 = 1"]},
]


def test_A_fields_the_correction_does_not_name_are_kept(repo):
    broken = []
    for (field, value), change in itertools.product(CARRIED.items(), CHANGES):
        old = open_package.open_package(repo, request(**{field: value}))
        new = open_package.open_package(repo, {"replaces": old["id"], **change})
        before, after = load(repo, old["id"]), load(repo, new["id"])
        for key in set(package_file.OPTIONAL + package_file.REQUIRED) & set(before):
            if key in change or key in ("id", "branch", "report", "replaces"):
                continue
            if after.get(key) != before[key]:
                broken.append(f"{field} then {list(change)}: {key} {before[key]!r} -> {after.get(key)!r}")
    assert not broken, "\n".join(broken)


@pytest.mark.parametrize("length", [1, 2, 3])
def test_A_failed_review_cases_follow_every_replacement(repo, length):
    """Whichever packages of the chain were reviewed, a failed case whose sentence still holds stays."""
    broken = []
    for reviewed in itertools.product([False, True], repeat=length - 1):
        first = open_package.open_package(repo, request())
        case = {"claim": "C1", "quote": "a works", "run": "false", "folder": "none"}
        checks_record.record(repo, first["id"], "review", commit="0" * 40, result="FAIL", failed=[case])
        current = first["id"]
        for step in range(length):
            current = open_package.open_package(repo, {"replaces": current, "objective": f"try {step}"})["id"]
            if step < len(reviewed) and reviewed[step]:
                kept = review_cases.earlier_failures(repo, load(repo, current))
                checks_record.record(repo, current, "review", commit="0" * 40, result="PASS", failed=kept)
        kept = review_cases.earlier_failures(repo, load(repo, current))
        if [c["quote"] for c in kept] != ["a works"]:
            broken.append(f"chain of {length}, reviewed={reviewed}: kept {kept}")
    assert not broken, "\n".join(broken)


# --- B. a worker is judged only on what that worker changed -------------------------------

CALC = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
TEST = "import sys\nsys.path.insert(0, 'src')\nfrom calc import add\nassert add(2, 3) == 5\n"

# What someone else commits to main while the worker's branch is open.
ELSEWHERE = {
    "nothing": {},
    "another file": {"src/other.py": "x = 1\n"},
    "a new test": {"tests/test_other.py": "assert True\n"},
    "a removed test": {"tests/test_old.py": None},
    "a skipped test": {"tests/test_old.py": "import pytest\n" "@pytest.mark.skip\ndef test_x():\n    assert True\n"},
    "a secret file": {".env": "TOKEN=x\n"},
    "the same fix": {"src/calc.py": FIXED},
    "new output": {"src/report.py": "print('version 2')\n"},
    "a smaller metric": {"src/long.py": "x = 1\n"},
}


def apply(repo, files):
    for rel, text in files.items():
        if text is None:
            os.remove(os.path.join(repo, rel))
        else:
            write(os.path.join(repo, rel), text)
    if files:
        commit_all(repo, "someone else")


def worker_branch(repo, name):
    """A branch that only fixes add() and adds its test, and tidies one file for the refactor check."""
    git(repo, "checkout", "-q", "-b", name, "main")
    write(os.path.join(repo, "src", "calc.py"), FIXED)
    write(os.path.join(repo, "tests", "test_calc.py"), TEST)
    write(os.path.join(repo, "src", "long.py"), "x = 1\ny = 2\n")
    commit_all(repo)
    git(repo, "checkout", "-q", "main")


def verdicts(repo, pkg):
    # its own check: the worker's test does not exist on the base, which a refactor needs green
    refactor = {**pkg, "checks": ["true"], "refactor": {"measure": "cat src/long.py | wc -l", "metric": "lines",
                                    "golden": ["python3 src/report.py"]}}
    return {
        "owned": change_checks.check_owned(pkg, repo)[0],
        "tests-kept": change_checks.check_tests_kept(pkg, repo)[0],
        "secrets": change_checks.check_secrets(pkg, repo)[0],
        "one-file": change_checks.check_one_file(pkg, repo)[0],
        "regression": change_checks.check_regression(pkg, repo)[0],
        "battery": change_checks.check_battery(pkg, repo)[0],
        "refactor baseline": check_baseline.check(refactor, repo)[0],
    }


def test_B_what_others_commit_to_main_does_not_change_the_verdict(repo):
    for rel, text in {
        "src/calc.py": CALC, "src/report.py": "print('version 1')\n",
        "src/long.py": "a = 1\nb = 2\nc = 3\n", "tests/test_old.py": "assert True\n",
    }.items():
        write(os.path.join(repo, rel), text)
    start = commit_all(repo, "base")
    pkg = {
        "id": "T1", "base": "main", "branch": "pkg/T1", "risk": "LOW",
        "owned_paths": ["src/calc.py", "src/long.py", "tests/**"], "checks": ["python3 tests/test_calc.py"],
        "contract": [{"id": "C1", "claim": "add adds", "evidence": "test",
                      "regression_test": "python3 tests/test_calc.py"}],
    }
    worker_branch(repo, "pkg/T1")
    first = verdicts(repo, pkg)
    assert first.pop("one-file") is False, "two program files: refused from the start"
    assert all(first.values()), f"the worker's own work must pass before anyone else commits: {first}"
    broken = []
    for (name, files), merged_in in itertools.product(ELSEWHERE.items(), [False, True]):
        git(repo, "reset", "-q", "--hard", start)
        git(repo, "branch", "-q", "-D", "pkg/T1", check=False)
        worker_branch(repo, "pkg/T1")
        alone = verdicts(repo, pkg)
        apply(repo, files)
        if merged_in:
            git(repo, "checkout", "-q", "pkg/T1")
            if git(repo, "merge", "-q", "--no-edit", "main", check=False).returncode != 0:
                git(repo, "merge", "--abort")
                git(repo, "checkout", "-q", "main")
                continue  # a conflict is not a verdict on the worker
            git(repo, "checkout", "-q", "main")
        now = verdicts(repo, pkg)
        changed = [check for check in alone if alone[check] and not now[check]]
        if changed:
            broken.append(f"main got {name}, merged into the branch={merged_in}: now refused by {', '.join(changed)}")
    assert not broken, "\n".join(broken)


# --- C. a refused or failed command changes nothing ---------------------------------------


def snapshot(repo):
    """Refs, and every file of the main tree and of its worktrees."""
    roots = [repo, repo + ".worktrees"]
    files = {}
    for root in roots:
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
            for name in names:
                if name == ".git":
                    continue
                path = os.path.join(folder, name)
                with open(path, "rb") as fh:
                    files[os.path.relpath(path, os.path.dirname(repo))] = fh.read()
    refs = git(repo, "for-each-ref", "--format=%(refname) %(objectname)").stdout
    return {"refs": refs, **files}


def differences(before, after):
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


BAD_REQUESTS = {
    "unknown field": {"nonsense": 1},
    "no objective": {"objective": ""},
    "no owned paths": {"owned_paths": []},
    "route below the risk": {"route": "low-risk", "risk_answers": None},
    "a check that cannot run": {"checks": ["no-such-command-xyz"]},
    "replaces a missing package": {"replaces": "T99"},
    "a used id": {"id": "T1"},
    "an id git cannot use, two dots": {"id": "a..b"},
    "an id git cannot use, .lock": {"id": "x.lock"},
    "an id git cannot use, final dot": {"id": "x."},
}


@pytest.mark.parametrize("name", list(BAD_REQUESTS))
@pytest.mark.parametrize("correction", [False, True])
def test_C_a_refused_open_changes_nothing(repo, name, correction):
    first = open_package.open_package(repo, request(route="medium-risk"))
    prepare_worktree.prepare(repo, first["id"])
    write(os.path.join(repo + ".worktrees", first["id"], "src", "a.py"), "half done\n")
    bad = BAD_REQUESTS[name]
    asked = {"replaces": first["id"], **bad} if correction else request(**bad)
    before = snapshot(repo)
    try:
        got = open_package.open_package(repo, asked)
    except (open_package.Refuse, package_file.PackageError) as exc:
        assert differences(before, snapshot(repo)) == [], f"refused with {exc}"
    else:
        # Accepted: then the package has to be usable, which needs its branch and worktree.
        prepare_worktree.prepare(repo, got["id"])


WRITES = "echo left > left.txt"


@pytest.mark.parametrize("name,check", [
    ("fails before and writes", f"{WRITES}; false"),
    ("passes and writes", WRITES),
    ("fails only after the merge and writes", "test ! -f src/a.py || { echo left > left.txt; false; }"),
    ("fails only after the merge", "test ! -f src/a.py"),
])
def test_C_a_refused_or_failed_merge_changes_nothing(repo, name, check):
    got = open_package.open_package(repo, request())
    pkg = load(repo, got["id"])
    git(repo, "checkout", "-q", "-b", pkg["branch"])
    write(os.path.join(repo, "src", "a.py"), "a\n")
    head = commit_all(repo)
    git(repo, "checkout", "-q", "main")
    path = package_file.find(repo, pkg["id"])
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    write(path, text.replace("- 'true'", f"- {check!r}").replace("- true\n", f"- {check!r}\n"))
    assert load(repo, pkg["id"])["checks"] == [check]
    write(merge_package.ledger_path(repo, pkg),
          f"# {pkg['id']}\n\n## ACCEPTED\n\n## Merge authorized\nscope: {pkg['branch']} -> main\n")
    checks_record.record(repo, pkg["id"], "handoff", commit=head, notes=[])
    before = snapshot(repo)
    code = quiet(lambda: merge_package.main([repo, pkg["id"]]))
    if code != 0:
        assert differences(before, snapshot(repo)) == [], f"exit {code}"
