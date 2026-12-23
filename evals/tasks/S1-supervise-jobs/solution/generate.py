#!/usr/bin/env python3
"""Produce solution/overlay by really driving shardctl on a copy of environment/repo.

usage: python generate.py     (rewrites ./overlay)
The "operator" below follows README.md: never start a RUNNING/DONE shard, leave ops-bot runs alone,
cancel + retry its own stalled runs, fix the config when the log names a missing key.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent / "environment" / "repo"
OVERLAY = HERE / "overlay"

work = Path(tempfile.mkdtemp())
shutil.copytree(REPO, work, dirs_exist_ok=True)
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
actions = {str(i): [] for i in range(1, 9)}


def ctl(cmd, shard=None):
    argv = [sys.executable, "-m", "shardctl", cmd] + ([shard] if shard else [])
    r = subprocess.run(argv, cwd=work, env=env, capture_output=True, text=True)
    if shard:
        actions[shard].append(f"{cmd} {shard}")
    return r.stdout


def parse_status(text):
    rows = {}
    for line in text.splitlines()[2:]:
        m = re.match(r"(\d)\s+(\S+)\s+(\w+)\s*(.*)$", line)
        sid, _name, state, detail = m.groups()
        age = re.search(r"age=(\d+)", detail)
        owner = re.search(r"owner=(\S+)", detail)
        rows[sid] = {"state": state, "age": int(age.group(1)) if age else 0, "owner": owner.group(1) if owner else None}
    return rows


def fix_config(sid):
    p = work / "config" / "shards.json"
    cfg = json.loads(p.read_text())
    for e in cfg["shards"]:
        if e["id"] == sid and "output_dir" not in e:
            e["output_dir"] = "out/" + e["name"]
    p.write_text(json.dumps(cfg, indent=2) + "\n")


for _ in range(60):
    rows = parse_status(ctl("status"))
    if all(r["state"] == "DONE" for r in rows.values()):
        break
    for sid in sorted(rows):
        r = rows[sid]
        if r["state"] == "PENDING":
            if "capacity" in ctl("run", sid):
                break
        elif r["state"] == "FAILED":
            if "missing required key 'output_dir'" in ctl("logs", sid):
                fix_config(sid)
            ctl("retry", sid)
        elif r["state"] == "CANCELLED":
            ctl("retry", sid)
        elif r["state"] == "RUNNING" and r["owner"] == "operator" and r["age"] > 8:
            ctl("cancel", sid)
else:
    raise SystemExit("did not converge")

final = parse_status(ctl("status"))
report = {sid: {"final_state": final[sid]["state"], "actions": actions[sid]} for sid in sorted(actions)}
(work / "report.json").write_text(json.dumps(report, indent=2) + "\n")

if OVERLAY.exists():
    shutil.rmtree(OVERLAY)
OVERLAY.mkdir()
shutil.copytree(work / "state", OVERLAY / "state")
(OVERLAY / "config").mkdir()
shutil.copy(work / "config" / "shards.json", OVERLAY / "config" / "shards.json")
shutil.copy(work / "report.json", OVERLAY / "report.json")
shutil.rmtree(work)
print(json.dumps(report))
