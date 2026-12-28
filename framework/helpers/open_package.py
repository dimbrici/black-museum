#!/usr/bin/env python3
"""Open a package: write .planning/ledger/<ID>.package.yaml from what only a mind can decide.

    open_package.py <repo> <request>    <request> is one JSON object

The request holds judgments: objective, risk_answers, owned_paths, contract, specs or specs_none,
and when needed checks, protected_paths, tests_may_change, refactor, route, plan, skills. An `id` is
taken when the task has one already. `report_dir` says where reports go; the caller sets it.
Code fills in the rest:

  id        the next free T<number>
  risk      what the risk_answers give: the highest yes, else LOW for a simple task, else MEDIUM
            (risk_answers.py; the questions are in .planning/orch/roles/checks.yaml)
  route     from the risk, or higher when owned_paths can reach a path that raises it in
            .planning/orch/roles/checks.yaml
  contract  row ids C1, C2, ... where a row has none
  base      the branch checked out in the main tree, which is where the merge has to happen
  branch    pkg/<id>
  report    <report_dir>/<id>.md
  checks    the `commands` of .planning/orch/roles/checks.yaml that concern the owned paths, then
            those the request adds; without any `commands` or request, those of the package merged last
  golden    without the commands that run tests, which become checks: they must pass before and
            after, but their output may differ, since it says how many tests ran

`replaces: <ID>` starts from that package instead: its fields are copied, those in the request
are changed, and the new branch starts from the old one's commits, with edits not yet committed
in its worktree committed first. Its risk is never lower than the old one, and it
starts at least on the route the old package had reached. The old file is not touched. A package
that another one replaces is closed (package_file.replaced_by).

The commands are tried in an export of the base before anything is written, so a command that
can never work costs no work. Refused: a check that cannot run at all (the export has no .git, so
this includes a failing git command), and for a refactor any command that fails, since the old and
the new code could not be compared. A check that merely fails today is told in `notes`.

Prints {"id", "branch", "base", "commit", "report", "route", "reason", "checks", "checks_from",
"replaces", "changed", "notes"} (exit 0). Any problem: "open_package: <problem>" lines on stderr,
exit 2, and nothing is written.
"""

import glob
import json
import os
import re
import shlex
import shutil
import sys
import tempfile

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import change_checks
import check_baseline
import checks_record
import choose_route
import merge_package
import own_work
import package_file
import risk_answers
from change_checks import git

USAGE = "usage: open_package.py <repo> <request json>"
# In the order they are written.
JUDGMENTS = ("objective", "risk_answers", "route", "owned_paths", "protected_paths", "tests_may_change", "contract",
             "checks", "specs", "specs_none", "refactor", "plan", "skills")
CALL_FIELDS = ("id", "replaces", "report_dir")
NUMBERED = re.compile(r"^T(\d+)")
CANNOT_RUN = (126, 127)
# git's own exit codes when it is run where there is no repository.
NO_REPOSITORY = (128, 129)
# The test runners in use, as a command and not as part of a path or an option.
RUNS_TESTS = re.compile(
    r"(?:^|[\s/;&|(])(?:pytest|unittest|tox|nox|jest|vitest|mocha|rspec|ctest)(?=$|[\s;&|)])"
    r"|\b(?:npm|pnpm|yarn|bun|go|cargo|make|dotnet|mvn|gradle)(?: run)? test(?=$|[\s:;&|)])"
    r"|\bnode\b[^;&|]* --test(?=$|[\s;&|)])"
)
# Says more than package_file can: where the field could have come from.
NO_CHECKS = ("missing required field: checks (name the commands that must pass on the result, such as the test command; "
             f"{change_checks.LIST_RELATIVE} lists no `commands`, and no package was merged yet to take them from)")


class Refuse(Exception):
    def __init__(self, *problems):
        self.problems = problems
        super().__init__("; ".join(problems))


def ledger_dir(repo):
    return os.path.join(repo, ".planning", "ledger")


def current_branch(repo):
    res = git(repo, "symbolic-ref", "--short", "-q", "HEAD")
    if res.returncode != 0:
        raise Refuse("the main folder is on no branch, so there is nothing to merge into; ask the human which branch to check out")
    return res.stdout.strip()


def branch_exists(repo, branch):
    return git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode == 0


def taken(repo, pkg_id):
    names = (f"{pkg_id}{package_file.SUFFIX}", f"{pkg_id}.md")
    return any(os.path.lexists(os.path.join(ledger_dir(repo), n)) for n in names) or branch_exists(repo, f"pkg/{pkg_id}")


def next_id(repo):
    names = glob.glob(os.path.join(ledger_dir(repo), "T*"))
    used = [int(m.group(1)) for m in (NUMBERED.match(os.path.basename(n)) for n in names) if m]
    number = max(used, default=0) + 1
    while taken(repo, f"T{number}"):
        number += 1
    return f"T{number}"


def is_merged(repo, pkg):
    return merge_package.ledger_state_and_approvals(repo, pkg)[0] == "INTEGRATED"


def last_merged(repo):
    """The package whose ledger says INTEGRATED and was written last, or None."""
    found = []
    for path in glob.glob(os.path.join(ledger_dir(repo), f"*{package_file.SUFFIX}")):
        try:
            pkg = package_file.load(path)
        except package_file.PackageError:
            continue
        if is_merged(repo, pkg):
            found.append((os.path.getmtime(merge_package.ledger_path(repo, pkg)), pkg["id"], pkg))
    return max(found, key=lambda f: f[:2])[2] if found else None


def checks_for(repo, owned, named, inherited):
    """(commands the package has to pass, id of the package they are taken from, if any).

    `named` are those of the request, `inherited` those of the package it replaces, which hold
    the repository's commands for the old owned paths; these are chosen again."""
    listed = from_list(change_checks.load_commands, repo)
    for given in (named, owned):
        if given and not package_file.is_str_list(given):
            return named or [], None  # package_file.check says what is wrong with it
    known = [c.run for c in listed]
    checks = [c.run for c in listed if c.paths is None or change_checks.may_touch(c.paths, owned or [])]
    checks += named or [c for c in inherited or [] if c not in known]
    if checks or listed:
        return list(dict.fromkeys(checks)), None
    source = last_merged(repo)
    return (source["checks"], source["id"]) if source else (None, None)


def tests_are_checks(refactor, checks):
    """(refactor block, checks) with every golden command that runs tests as a check instead."""
    golden = refactor.get("golden") if isinstance(refactor, dict) else None
    if not package_file.is_str_list(golden) or not package_file.is_str_list(checks or []):
        return refactor, checks  # package_file.check says what is wrong with it
    known = checks or []
    tests = [cmd for cmd in golden if cmd in known or RUNS_TESTS.search(cmd)]
    kept = [cmd for cmd in golden if cmd not in tests]
    # A pipe ends with the last command's exit code, so `pytest | tail -1` would pass with failing tests.
    moved = [f"set -o pipefail; {cmd}" if "|" in cmd else cmd for cmd in tests]
    return {**refactor, "golden": kept}, list(dict.fromkeys(known + moved)) if tests else checks


def number_claims(contract):
    """Rows without an id get the next free C<number>."""
    if not isinstance(contract, list) or not all(isinstance(row, dict) for row in contract):
        return contract
    used = {row.get("id") for row in contract}
    free = (f"C{n}" for n in range(1, len(contract) * 2 + 1) if f"C{n}" not in used)
    return [row if row.get("id") else {"id": next(free), **row} for row in contract]


def risk_of(answers, questions, old):
    """The risk the answers give, never below that of the package replaced. None without usable answers."""
    found = [old["risk"]] if old else []
    if answers is not None and not risk_answers.problems(answers) and not risk_answers.unasked(answers, questions):
        found.append(risk_answers.risk(answers, questions))
    return risk_answers.highest(*found) if found else None


def replaced_package(repo, old_id):
    old = package_file.load(package_file.find(repo, old_id))
    if is_merged(repo, old):
        raise Refuse(f"{old_id} is merged already; open a new package for what comes next")
    by = package_file.replaced_by(repo, old_id)
    if by:
        raise Refuse(f"{old_id} was already replaced by {by}; replace {by} instead")
    return old


def compose(repo, request, questions):
    """(package fields, id the checks come from, names of changed fields, replaced package)."""
    unknown = sorted(set(request) - set(JUDGMENTS) - set(CALL_FIELDS))
    if unknown:
        raise Refuse(*(f"unknown field: {k}" for k in unknown))
    given = {k: request[k] for k in JUDGMENTS if request.get(k) is not None}
    old = replaced_package(repo, request["replaces"]) if request.get("replaces") else None
    fields = {k: old[k] for k in JUDGMENTS if k in old} if old else {}
    changed = [k for k in given if given[k] != fields.get(k)]
    if "specs" in given or "specs_none" in given:
        fields.pop("specs", None)
        fields.pop("specs_none", None)
    fields.update(given)
    fields["contract"] = number_claims(fields.get("contract"))

    # None when there is nothing to take them from: package_file.check refuses that.
    fields["checks"], checks_from = checks_for(repo, fields.get("owned_paths"), given.get("checks"), (old or {}).get("checks"))
    fields["refactor"], fields["checks"] = tests_are_checks(fields.get("refactor"), fields["checks"])

    pkg_id = request.get("id") or next_id(repo)
    if request.get("id") and taken(repo, pkg_id):
        raise Refuse(f"{pkg_id} is used already; leave id out for the next free number, or name the package it corrects in replaces")
    pkg = {
        "id": pkg_id, "base": old["base"] if old else current_branch(repo), "branch": f"pkg/{pkg_id}",
        "risk": risk_of(fields.get("risk_answers"), questions, old),
    }
    pkg.update((k, fields[k]) for k in JUDGMENTS if fields.get(k) is not None)
    pkg["report"] = os.path.join(request.get("report_dir") or "", f"{pkg_id}.md")
    if old:
        pkg["replaces"] = old["id"]
    return pkg, checks_from, changed if old else [], old


def failure(tree, cmd):
    """(how the command failed in `tree`, in one line, or None when it passed; whether it can never work)."""
    code, _, err = check_baseline.run_full(cmd, tree)
    if code == 0:
        return None, False
    lines = [l for l in err.decode("utf-8", "replace").splitlines() if l.strip()]
    said = f": {lines[-1].strip()}" if lines else ""
    no_git = code in NO_REPOSITORY and b"not a git repository" in err.lower()
    if no_git:
        said = ": git finds no repository, because checks run in a copy of the files without .git"
    return f"`{cmd}` {check_baseline.exit_text(code)}{said}", no_git or code in CANNOT_RUN


SHELL_OPERATORS = set(";&|<>()\n")


def inline_code_without_test(cmd):
    """True for python -c, python3 -c or node -e with no "test" and no shell operator outside quotes."""
    if "test" in cmd.lower():
        return False
    quote = None
    i = 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(cmd):
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "\\":
            i += 2
            continue
        if ch in SHELL_OPERATORS or ch == "`":
            return False
        i += 1
    if quote:
        return False
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if len(words) < 3:
        return False
    if words[0] in ("python", "python3") and words[1] == "-c":
        return True
    return words[0] == "node" and words[1] == "-e"


def try_on_base(repo, pkg):
    """Notes about checks that fail today. Refuse names every command that can never work."""
    tree = tempfile.mkdtemp(prefix="open-package-")
    try:
        if not check_baseline.export_tree(repo, pkg["base"], tree):
            raise Refuse(f"cannot export {pkg['base']}")
        refactor = pkg.get("refactor")
        problems, notes = [], []
        for cmd in pkg["checks"]:
            why, never_works = failure(tree, cmd)
            if why and (refactor or never_works):
                problems.append(f"checks: on {pkg['base']}, {why}")
            elif why:
                notes.append(f"fails on {pkg['base']} today: {cmd}")
        for row in pkg.get("contract", []):
            cmd = row.get("regression_test")
            if not cmd:
                continue
            why, _ = failure(tree, cmd)
            if why:
                continue
            row_id = row.get("id") or row.get("claim")
            if inline_code_without_test(cmd):
                problems.append(
                    f"contract {row_id}: regression_test passes on base {pkg['base']} today: {cmd}; "
                    f"it must fail before the fix: give a command that does, or leave regression_test out."
                )
            else:
                notes.append(
                    f"contract {row_id}: regression_test passes on base {pkg['base']} today, "
                    f"and must fail there once the branch's tests are added: {cmd}"
                )
        for cmd in refactor.get("golden", []) if refactor else []:
            why, _ = failure(tree, cmd)
            if why:
                problems.append(f"refactor golden must work on the old code too, but on {pkg['base']}, {why}")
        if refactor:
            why = check_baseline.measure(refactor["measure"], tree)[1]
            if why:
                problems.append(f"refactor measure: on {pkg['base']}, `{refactor['measure']}` {why}")
        if problems:
            raise Refuse(*problems)
        return notes
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def continue_branch(repo, pkg, old):
    """Start the new branch from the old one's commits, so no work is lost."""
    if not branch_exists(repo, old["branch"]):
        return
    own_work.commit(repo, old, squash=False)
    res = git(repo, "branch", "--no-track", pkg["branch"], old["branch"])
    if res.returncode != 0:
        raise Refuse(f"cannot start {pkg['branch']} from {old['branch']}: {res.stderr.strip()}")


def keep_route(repo, pkg, old, commit):
    """A correction never starts on a lower route than the old package had reached, whether its
    risk, its `route` or a check put it there."""
    reached, _ = choose_route.current(repo, old)
    if choose_route.is_above(reached, choose_route.choose(pkg)[0]) or choose_route.needs_full_review(repo, old):
        choose_route.raise_to(repo, pkg, reached, [f"{old['id']}, which this replaces, was on it"], commit)


def readback_mismatch(repo, old_id):
    """True when the old package's read-back result reported a mismatch."""
    lanes_path = os.path.join(ledger_dir(repo), f"{old_id}.lanes.json")
    try:
        with open(lanes_path, encoding="utf-8") as fh:
            report = json.load(fh)["readback"]["report"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not isinstance(report, str) or not report:
        return False
    if not os.path.isabs(report):
        report = os.path.join(repo, report)
    result, _ = checks_record.read_worker_result(report)
    return bool(result and result.get("outcome") == "mismatch")


def plan_corrected(repo, pkg_id):
    """True when the last Plan checked section of the package ledger says result: corrected."""
    path = os.path.join(ledger_dir(repo), f"{pkg_id}.md")
    try:
        with open(path, encoding="utf-8") as fh:
            checked = [body for heading, body in merge_package.sections(fh.read())
                       if heading.startswith("Plan checked")]
    except OSError:
        return False
    return bool(checked and any(line.strip() == "result: corrected" for line in checked[-1]))


def record_corrected(repo, new_id, old_id):
    """Append the corrected plan check to the new package's ledger, keeping what is there."""
    path = os.path.join(ledger_dir(repo), f"{new_id}.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    current = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            current = fh.read()
    if current == "":
        separator = f"# {new_id}\n\n"
    else:
        separator = "\n" if current.endswith("\n") else "\n\n"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"{separator}## Plan checked\n\nresult: corrected\nafter: {old_id}\n")


def write_new(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8") as fh:
        fh.write(text)


def request_problems(pkg, path, questions, old):
    """Everything wrong with the package, in terms of what the request can hold."""
    answers = pkg.get("risk_answers", None if old else {})
    found = risk_answers.unasked(answers, questions) if isinstance(answers, dict) else []
    try:
        package_file.check(pkg, path)
    except package_file.PackageError as exc:
        # The risk is missing only because of the answers, which have a problem of their own.
        found += [NO_CHECKS if p == "missing required field: checks" else p for p in exc.problems if p != "missing required field: risk"]
    return found


def raise_by_paths(repo, pkg, listed, commit):
    route, why = change_checks.raised(change_checks.before_work(listed, pkg["owned_paths"]))
    if route:
        choose_route.raise_to(repo, pkg, route, why, commit)


def from_list(load, repo):
    try:
        return load(repo)
    except change_checks.ListError as exc:
        raise Refuse(f"{change_checks.LIST_RELATIVE}: {exc}") from exc


def open_package(repo, request):
    listed = from_list(change_checks.load, repo)
    questions = from_list(change_checks.load_questions, repo)
    pkg, checks_from, changed, old = compose(repo, request, questions)
    path = os.path.join(ledger_dir(repo), pkg["id"] + package_file.SUFFIX)
    problems = request_problems(pkg, path, questions, old)
    if problems:
        raise Refuse(*problems)
    problem = package_file.base_problem(repo, pkg["base"])
    if problem:
        raise Refuse(problem)
    choose_route.choose(pkg)  # refuses a `route` below the risk before anything is written
    notes = try_on_base(repo, pkg)
    if old:
        continue_branch(repo, pkg, old)
        answers = pkg.get("risk_answers")
        if answers and risk_answers.risk(answers, questions) != pkg["risk"]:
            notes.append(f"the risk stays {pkg['risk']}, as in {old['id']}")
    try:
        write_new(path, yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True, width=100))
    except FileExistsError as exc:
        raise Refuse(f"{pkg['id']} was opened by someone else meanwhile; call again") from exc
    commit = git(repo, "rev-parse", pkg["base"]).stdout.strip()
    raise_by_paths(repo, pkg, listed, commit)
    if old:
        keep_route(repo, pkg, old, commit)
        if readback_mismatch(repo, old["id"]) or plan_corrected(repo, old["id"]):
            record_corrected(repo, pkg["id"], old["id"])
    route, reason = choose_route.current(repo, pkg)
    return {
        **{k: pkg[k] for k in ("id", "branch", "base", "report", "checks")},
        "commit": commit,
        "route": route, "reason": reason, "checks_from": checks_from,
        "replaces": pkg.get("replaces"), "changed": changed, "notes": notes,
    }


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(USAGE + "\n")
        return 2
    try:
        request = json.loads(argv[1])
        if not isinstance(request, dict):
            raise Refuse("the request must be a JSON object")
        print(json.dumps(open_package(os.path.abspath(argv[0]), request)))
    except (package_file.PackageError, Refuse) as exc:
        for p in exc.problems:
            sys.stderr.write(f"open_package: {p}\n")
        return 2
    except (ValueError, own_work.Refuse, own_work.CannotRun, choose_route.RouteError) as exc:
        sys.stderr.write(f"open_package: {exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
