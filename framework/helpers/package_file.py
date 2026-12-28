#!/usr/bin/env python3
"""Load and check a package record: .planning/ledger/<ID>.package.yaml.

    package_file.py <path>     print "package_file: ok <id>" (exit 0), or each
                               problem on stderr (exit 2)

Run inside a git repo, it also requires base to be a local branch there: the package is
merged into it.

Required: id, objective, risk (LOW|MEDIUM|HIGH), base, branch (not base),
owned_paths, contract (list of {id, claim, evidence}, ids unique, ^[A-Z]+[0-9]+$),
checks, report, and exactly one of specs or specs_none.
specs: non-empty list of "<path>.md" or "<path>.md#<heading>" (repo-relative).
specs_none: a reason string, when the package implements no spec section.
contract holds the choices the human's request left open, and [] says there are none.
Optional: risk_answers (what set the risk, see risk_answers.py),
shape (in a few lines: the functions and types to add or change, and where),
on_failure (one line: what stays, what is undone and what the user sees when an outside call fails or the run stops halfway),
route (low-risk|medium-risk|high-risk, ROUTES lowest first; choose_route
may only be raised by it), plan (path of the Planner's plan report, when the package
is one of several from that plan), replaces (id of the package this one corrects, which is then
closed), worktree, protected_paths, executor, skills (narrows the executor
card's skill list; build_brief refuses others), tests_may_change
(list of globs, owns semantics: test files exempt from the tests-kept check).
A contract item may also carry regression_test: a shell command that must fail
on the base tree and pass on the branch head.
refactor: {metric, measure, direction, golden}: the package is a refactor. metric names
what must improve; measure is a shell command whose last non-empty stdout line is a number;
direction is lower (default) or higher, the better way; golden lists shell commands whose
stdout and exit code must be identical on base and head. Unknown keys inside it are an error.
Unknown top-level keys are an error.
A small task needs no contract: one of LOW risk that is not raised by `route` and not part of a
`plan`. The human's request is the whole assignment then.
claim_ids(pkg): what the work has to answer for: the contract ids, or `request` when there are none.

owns(owned_paths, relpath): an entry ending in "/" is a directory prefix; an
entry with "*" or "?" is a glob on the whole path where wildcards never cross
"/" (except "**", which matches across directories); any other entry names a
file or a folder, matching the path itself and everything under entry/.

request_path(repo, id), request(repo, id): the human's own messages, a JSON list in
.planning/ledger/<ID>.request.json that orch_open or orch_run saved; [] without that file.
changed(repo, base, branch): the files a branch changed; a moved file counts under both names.

spec_refs(pkg): list of (path, heading or None) from specs; [] for specs_none.
"""

import glob
import json
import os
import re
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import risk_answers

USAGE = "usage: package_file.py <path>"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")
CONTRACT_ID_RE = re.compile(r"^[A-Z]+[0-9]+$")
ROUTES = ("low-risk", "medium-risk", "high-risk")
REQUIRED = ("id", "objective", "risk", "base", "branch", "owned_paths", "contract", "checks", "report")
MISSING = {"contract": " (one row for each choice the request leaves open; [] when there are none)"}
SPEC_KEYS = ("specs", "specs_none")
OPTIONAL = ("risk_answers", "shape", "on_failure", "route", "plan", "replaces", "worktree", "protected_paths", "executor", "skills", "tests_may_change", "refactor")
REFACTOR_KEYS = ("metric", "measure", "direction", "golden")
DIRECTIONS = ("lower", "higher")
SUFFIX = ".package.yaml"
# The id of a claim about the human's words themselves; no contract id can look like it.
REQUEST = "request"


class PackageError(Exception):
    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def _str(value):
    return isinstance(value, str) and value.strip() != ""


def is_str_list(value):
    return isinstance(value, list) and all(isinstance(v, str) and v for v in value)


def _refactor_problems(block):
    if not isinstance(block, dict):
        return ["refactor must be a mapping of metric, measure, direction, golden"]
    probs = [f"refactor: {k} must be a non-empty string" for k in ("metric", "measure") if not _str(block.get(k))]
    if block.get("direction", "lower") not in DIRECTIONS:
        probs.append(f"refactor: direction must be one of {'|'.join(DIRECTIONS)}, got {block['direction']!r}")
    golden = block.get("golden", [])
    if not isinstance(golden, list) or not all(_str(g) for g in golden):
        probs.append("refactor: golden must be a list of non-empty strings")
    probs += [f"refactor: unknown key {k}" for k in sorted(set(block) - set(REFACTOR_KEYS), key=str)]
    return probs


def split_spec(ref):
    path, sep, heading = ref.partition("#")
    return path, (heading.strip() if sep else None)


def _spec_ref_problem(ref):
    if not isinstance(ref, str) or not ref.strip():
        return f"specs entry {ref!r} must be a non-empty string"
    path, heading = split_spec(ref)
    if path.startswith("/") or ".." in path.split("/"):
        return f"specs entry {ref!r}: path must be relative, with no '..'"
    if not path.endswith(".md") or path == ".md":
        return f"specs entry {ref!r}: path must end in .md"
    if heading == "":
        return f"specs entry {ref!r}: heading is empty after '#'"
    return None


def _spec_problems(data):
    has, has_none = "specs" in data, "specs_none" in data
    if has == has_none:
        return ["name the spec sections in specs, or give specs_none with a reason (exactly one)"]
    if has_none:
        return [] if _str(data["specs_none"]) else ["specs_none must be a non-empty string"]
    specs = data["specs"]
    if not isinstance(specs, list) or not specs:
        return ["specs must be a non-empty list of strings"]
    return [p for p in map(_spec_ref_problem, specs) if p]


def spec_refs(pkg):
    return [split_spec(ref) for ref in pkg.get("specs") or []]


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except OSError as exc:
        raise PackageError([f"cannot read {path}: {exc.strerror}"])
    except yaml.YAMLError as exc:
        raise PackageError([f"invalid YAML in {path}: {str(exc).splitlines()[0]}"])
    if not isinstance(data, dict):
        raise PackageError(["package file must be a mapping of fields"])
    return check(data, path)


def is_blank(value):
    """A field that was left blank; "missing required field" says so already."""
    return value in (None, "", [])


def is_small(data):
    return data.get("risk") == "LOW" and data.get("route") in (None, "low-risk") and not data.get("plan")


def claim_ids(pkg):
    return [row["id"] for row in pkg["contract"]] or [REQUEST]


def _key_problems(data):
    allowed = (*REQUIRED, *OPTIONAL, *SPEC_KEYS)
    probs = [f"unknown key: {key}" for key in data if key not in allowed]
    # An empty list is an answer: no command of the repository concerns this package, or no choice is open.
    left_out = {key for key in ("checks", "contract") if data.get(key) == []}
    if is_small(data):
        left_out.add("contract")
    probs += [f"missing required field: {key}{MISSING.get(key, '')}" for key in REQUIRED if is_blank(data.get(key)) and key not in left_out]
    return probs


def _id_problems(data, path):
    pkg_id = data.get("id")
    if pkg_id is None or pkg_id == "":
        return []
    if not isinstance(pkg_id, str) or not ID_RE.match(pkg_id):
        return [f"id {pkg_id!r} must match {ID_RE.pattern}"]
    name = os.path.basename(path)
    if name != pkg_id + SUFFIX:
        return [f"id {pkg_id!r} does not match the file name {name!r}"]
    return []


def _text_problems(data):
    """The fields that hold one value: text, or one of a few words."""
    probs = [
        f"{key} must be a non-empty string"
        for key in ("objective", "base", "branch", "report")
        if data.get(key) not in (None, "") and not _str(data[key])
    ]
    if data.get("risk") not in (None, "", *risk_answers.RISKS):
        probs.append(f"risk must be one of {'|'.join(risk_answers.RISKS)}, got {data['risk']!r}")
    if _str(data.get("branch")) and data["branch"] == data.get("base"):
        probs.append("branch must differ from base")
    probs += [
        f"{key} must be a non-empty string"
        for key in ("shape", "on_failure", "plan", "replaces", "worktree", "executor")
        if key in data and not _str(data[key])
    ]
    if _str(data.get("on_failure")) and "\n" in data["on_failure"].strip():
        probs.append("on_failure must be one line")
    if "route" in data and data["route"] not in ROUTES:
        probs.append(f"route must be one of {'|'.join(ROUTES)}, got {data['route']!r}")
    return probs


def _list_problems(data):
    probs = [
        f"{key} must be a list of non-empty strings"
        for key in ("owned_paths", "checks")
        if not is_blank(data.get(key)) and not is_str_list(data[key])
    ]
    probs += [
        f"{key} must be a list of strings"
        for key in ("protected_paths", "skills", "tests_may_change")
        if key in data and not is_str_list(data[key])
    ]
    return probs


def _contract_item_problems(i, item, seen):
    """Problems of the i-th contract item. Adds its id to `seen`."""
    if not isinstance(item, dict):
        return [f"contract item {i} must be a mapping"]
    probs = []
    cid = item.get("id")
    if not isinstance(cid, str) or not CONTRACT_ID_RE.match(cid):
        probs.append(f"contract item {i}: id {cid!r} must match {CONTRACT_ID_RE.pattern}")
    elif cid in seen:
        probs.append(f"contract: duplicate id {cid}")
    else:
        seen.add(cid)
    probs += [f"contract item {i}: missing {field}" for field in ("claim", "evidence") if not _str(item.get(field))]
    if "regression_test" in item and not _str(item["regression_test"]):
        probs.append(f"contract item {i}: regression_test must be a non-empty string")
    extra = set(item) - {"id", "claim", "evidence", "regression_test"}
    if extra:
        probs.append(f"contract item {i}: unknown key {min(extra)}")
    return probs


def _contract_problems(contract):
    if is_blank(contract):
        return []
    if not isinstance(contract, list):
        return ["contract must be a list"]
    seen = set()
    return [p for i, item in enumerate(contract, 1) for p in _contract_item_problems(i, item, seen)]


def check(data, path):
    """The fields, if they make a valid package file at `path`; else PackageError with every problem."""
    probs = _key_problems(data) + _spec_problems(data) + _id_problems(data, path)
    probs += _text_problems(data) + _list_problems(data)
    if "refactor" in data:
        probs += _refactor_problems(data["refactor"])
    if "risk_answers" in data:
        probs += risk_answers.problems(data["risk_answers"])
    probs += _contract_problems(data.get("contract"))
    if probs:
        raise PackageError(probs)
    return {**data, "contract": data.get("contract") or []}


def base_problem(repo, base):
    """Why base cannot be merged into, or None. Outside a git repo there is nothing to check."""

    def git(*args):
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=False).returncode

    if git("rev-parse", "--git-dir") != 0 or git("rev-parse", "--verify", "-q", f"refs/heads/{base}") == 0:
        return None
    return f"base must be a local branch, such as main; there is no branch {base}"


def replaced_by(repo, pkg_id):
    """The id of the package that says it replaces pkg_id, or None. Read from the package files,
    so there is no second record that could disagree."""
    for path in sorted(glob.glob(os.path.join(repo, ".planning", "ledger", "*" + SUFFIX))):
        try:
            with open(path, encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(data, dict) and data.get("replaces") == pkg_id:
            return os.path.basename(path)[: -len(SUFFIX)]
    return None


def find(repo, pkg_id):
    path = os.path.join(repo, ".planning", "ledger", f"{pkg_id}{SUFFIX}")
    if not os.path.isfile(path):
        raise PackageError([f"no package file for {pkg_id}: {path}"])
    return path


def request_path(repo, pkg_id):
    return os.path.join(repo, ".planning", "ledger", f"{pkg_id}.request.json")


def request(repo, pkg_id):
    path = request_path(repo, pkg_id)
    try:
        with open(path, encoding="utf-8") as fh:
            messages = json.load(fh)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise PackageError([f"cannot read {path}: {exc}"])
    if not is_str_list(messages):
        raise PackageError([f"{path} must be a list of messages"])
    return messages


def _glob_regex(pattern):
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        c = pattern[i]
        out.append("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c))
        i += 1
    return re.compile("".join(out) + r"\Z", re.DOTALL)


# Ledger and package files sit under .planning/ and may be uncommitted; they never make
# a tree count as dirty.
STATUS_PATHSPEC = ("--", ".", ":(exclude).planning")

def owns(owned_paths, relpath):
    for entry in owned_paths:
        if entry.endswith("/"):
            if relpath.startswith(entry):
                return True
        elif "*" in entry or "?" in entry:
            if _glob_regex(entry).match(relpath):
                return True
        elif relpath == entry or relpath.startswith(entry + "/"):
            return True
    return False


def changed(repo, base, branch):
    """[(status letter, path)] for base...branch, or None when git cannot tell. `--no-renames` gives
    a moved file as one deleted and one added; `-z` gives names as they are, not quoted."""
    cmd = ["git", "-C", repo, "diff", "--name-status", "--no-renames", "-z", f"{base}...{branch}"]
    res = subprocess.run(cmd, capture_output=True, check=False)
    if res.returncode != 0:
        return None
    fields = res.stdout.decode("utf-8", errors="replace").split("\0")
    return [(status[:1], path) for status, path in zip(fields[::2], fields[1::2])]


def main(argv):
    if len(argv) != 1:
        sys.stderr.write(USAGE + "\n")
        return 2
    try:
        pkg = load(argv[0])
        problem = base_problem(".", pkg["base"])
        if problem:
            raise PackageError([problem])
    except PackageError as exc:
        for p in exc.problems:
            sys.stderr.write(f"package_file: {p}\n")
        return 2
    print(f"package_file: ok {pkg['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
