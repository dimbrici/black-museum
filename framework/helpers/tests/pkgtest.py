"""Shared fixtures for package helper tests: temp git repos and package files."""

import os
import subprocess
import sys

HELPERS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BASE_PKG = """id: {id}
objective: "do the thing"
risk: LOW
base: main
branch: pkg/{id}
owned_paths: [src/a.py, "tests/**"]
specs: [".planning/specs/s.md#Feature A"]
contract:
  - {{id: C1, claim: "a works", evidence: "make test"}}
checks: ["true"]
report: {report}
"""


def git(cwd, *args, check=True):
    return subprocess.run(
        ["git", "-C", cwd, *args], capture_output=True, text=True, check=check
    )


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def make_repo(tmp):
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "commit.gpgsign", "false")
    write(os.path.join(repo, "README.md"), "hi\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    # on disk only, never committed
    write(os.path.join(repo, ".planning", "specs", "s.md"), "# Spec\n\n## Feature A\n\ntext\n")
    return repo


def commit_all(repo, msg="work"):
    # .planning/ holds the orchestrator's ledger and package files, not package work
    git(repo, "add", "-A", "--", ".", ":(exclude).planning")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def write_package(repo, pkg_id="T1", report=None, text=None):
    report = report or os.path.join(os.path.dirname(repo), f"{pkg_id}-report.md")
    path = os.path.join(repo, ".planning", "ledger", f"{pkg_id}.package.yaml")
    write(path, text if text is not None else BASE_PKG.format(id=pkg_id, report=report))
    return path


def run_script(name, *args, env=None):
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run(
        [sys.executable, os.path.join(HELPERS_DIR, name), *args],
        capture_output=True,
        text=True,
        check=False,
        env=full,
    )
