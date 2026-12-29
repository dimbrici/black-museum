"""The record of passed checks: .planning/ledger/<ID>.checks.json.

Written only by the check helpers (the handoff check on "ready", the review recorder on a
PASS verdict), and read by the merge step. Each entry names the branch head it was
made at, so a later commit makes the record stale. The ledger text is prose the
Orchestrator writes; this file is what the checks themselves said.

    {"handoff": {"commit": "<sha>", "notes": ["touches: src/auth/login.py"]},
     "raised": {"commit": "<sha>", "route": "medium-risk", "why": ["touches: src/auth/login.py"]},
     "review": {"commit": "<sha>", "result": "PASS",
      "failed": [<every case that failed a review of this package or one it replaces, see review_cases>]},
     "goldfish": {"answered": true, "findings": [<see record_goldfish>]}}

`notes` are for the reviewer. `raised` is the one entry that a later commit does not make stale.
"""

import json
import os
import subprocess

SUFFIX = ".checks.json"
RESULT_SUFFIX = ".result.json"


def result_path(report_path):
    """The worker's result file sits beside the report."""
    return report_path + RESULT_SUFFIX


def read_worker_result(report_path):
    """Read <report_path>.result.json, written by the worker's session.

    Returns (data, None) on a valid object with string `kind` and `outcome`,
    else (None, detail).
    """
    target = result_path(report_path)
    try:
        with open(target, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None, f"result file not found: {target} (the worker has not stopped with a result yet)"
    except (OSError, ValueError) as exc:
        return None, f"unreadable result file {target}: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("kind"), str) or not isinstance(data.get("outcome"), str):
        return None, f"invalid result file {target}: expected JSON object with kind and outcome"
    return data, None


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
