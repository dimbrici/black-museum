"""The record of passed checks: .planning/ledger/<ID>.checks.json.

Written only by the check helpers (the handoff check on "ready", the review recorder on a
PASS verdict), and read by the merge step. Each entry names the branch head it was
made at, so a later commit makes the record stale. The ledger text is prose the
Orchestrator writes; this file is what the checks themselves said.

    {"handoff": {"commit": "<sha>"}, "review": {"commit": "<sha>", "result": "PASS"}}
"""

import json
import os
import subprocess

SUFFIX = ".checks.json"


def path(repo, pkg_id):
    return os.path.join(repo, ".planning", "ledger", pkg_id + SUFFIX)


def branch_head(repo, branch):
    res = subprocess.run(
        ["git", "-C", repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"],
        capture_output=True, text=True, check=False,
    )
    return res.stdout.strip() if res.returncode == 0 else None


def load(repo, pkg_id):
    try:
        with open(path(repo, pkg_id), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record(repo, pkg_id, kind, **fields):
    data = load(repo, pkg_id)
    data[kind] = fields
    target = path(repo, pkg_id)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")


def current(repo, pkg_id, kind, head):
    """The record of `kind` if it was made at `head`, else None."""
    entry = load(repo, pkg_id).get(kind)
    return entry if isinstance(entry, dict) and entry.get("commit") == head else None


def record_gate(repo, pkg_id, commit, result, findings):
    """Record the automatic gate. A FAIL or UNMEASURED also leaves a "gate_raised" record that
    a later PASS does not clear: once raised to medium-risk, the package keeps its review."""
    record(repo, pkg_id, "gate", commit=commit, result=result, findings=findings)
    if result != "PASS":
        record(repo, pkg_id, "gate_raised", commit=commit, result=result)
