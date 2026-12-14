import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

HELPERS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(HELPERS_DIR))
SCRIPT = os.path.join(HELPERS_DIR, "resolve_skills.py")


def run_cli(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


@pytest.fixture
def roles(tmp_path):
    path = os.path.join(str(tmp_path), "roles")
    os.makedirs(path)
    return path


@pytest.fixture
def skills(tmp_path):
    path = os.path.join(str(tmp_path), "skills")
    os.makedirs(path)
    return path


def test_resolves_declared_skills_in_order_stripping_section_comments(roles, skills):
    write(
        os.path.join(roles, "executor.md"),
        "---\n"
        "role: implementation\n"
        "skills:\n"
        "  - deliver-task  # Start, Fix\n"
        "  - code-factory\n"
        "  - measure-code\n"
        "---\n\n# Executor\n",
    )
    for sid in ("deliver-task", "code-factory", "measure-code"):
        write(os.path.join(skills, sid, "SKILL.md"), f"# {sid}\n")

    res = run_cli(roles, skills, "implementation")
    assert res.returncode == 0, res.stderr
    expected = [
        os.path.abspath(os.path.join(skills, sid, "SKILL.md"))
        for sid in ("deliver-task", "code-factory", "measure-code")
    ]
    assert res.stdout.splitlines() == expected


def test_deduplicates_repeated_skill_ids_preserving_first_order(roles, skills):
    write(
        os.path.join(roles, "reviewer.md"),
        "---\n"
        "role: reviewer\n"
        "skills:\n"
        "  - deliver-task  # Review\n"
        "  - review-structure  # Diff mode\n"
        "  - review-structure  # Boundaries mode\n"
        "---\n",
    )
    for sid in ("deliver-task", "review-structure"):
        write(os.path.join(skills, sid, "SKILL.md"), f"# {sid}\n")

    res = run_cli(roles, skills, "reviewer")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        os.path.abspath(os.path.join(skills, "deliver-task", "SKILL.md")),
        os.path.abspath(os.path.join(skills, "review-structure", "SKILL.md")),
    ]


def test_fails_closed_on_unknown_role(roles, skills):
    write(
        os.path.join(roles, "planner.md"),
        "---\nrole: planning\nskills:\n  - deliver-task\n---\n",
    )
    write(os.path.join(skills, "deliver-task", "SKILL.md"), "# deliver-task\n")

    res = run_cli(roles, skills, "nonexistent")
    assert res.returncode == 2
    assert "nonexistent" in res.stderr


def test_fails_closed_on_missing_skill_file(roles, skills):
    write(
        os.path.join(roles, "planner.md"),
        "---\nrole: planning\nskills:\n  - deliver-task\n  - ghost-skill\n---\n",
    )
    write(os.path.join(skills, "deliver-task", "SKILL.md"), "# deliver-task\n")

    res = run_cli(roles, skills, "planning")
    assert res.returncode == 2
    assert "ghost-skill" in res.stderr


def test_fails_closed_on_duplicate_role_cards(roles, skills):
    for fname in ("a.md", "b.md"):
        write(
            os.path.join(roles, fname),
            "---\nrole: planning\nskills:\n  - deliver-task\n---\n",
        )
    write(os.path.join(skills, "deliver-task", "SKILL.md"), "# deliver-task\n")

    res = run_cli(roles, skills, "planning")
    assert res.returncode == 2
    assert "multiple" in res.stderr.lower()


def test_fails_closed_on_path_traversal_skill_id(roles, skills):
    write(
        os.path.join(roles, "planner.md"),
        "---\nrole: planning\nskills:\n  - ../escape\n---\n",
    )

    res = run_cli(roles, skills, "planning")
    assert res.returncode == 2
    assert "invalid skill id" in res.stderr.lower()


def test_fails_closed_on_empty_skills_list(roles, skills):
    write(
        os.path.join(roles, "planner.md"),
        "---\nrole: planning\n---\n",
    )

    res = run_cli(roles, skills, "planning")
    assert res.returncode == 2
    assert "no skills" in res.stderr.lower()


def test_ignores_non_role_markdown_files(roles, skills):
    write(os.path.join(roles, "notes.md"), "# Notes\nNo front matter.\n")
    write(
        os.path.join(roles, "researcher.md"),
        "---\nrole: research\nskills:\n  - settle-question  # Research lane\n---\n",
    )
    write(os.path.join(skills, "settle-question", "SKILL.md"), "# settle-question\n")

    res = run_cli(roles, skills, "research")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        os.path.abspath(os.path.join(skills, "settle-question", "SKILL.md")),
    ]


def test_lists_declared_roles_sorted(roles, skills):
    write(
        os.path.join(roles, "executor.md"),
        "---\nrole: implementation\nskills:\n  - code-factory\n---\n",
    )
    write(
        os.path.join(roles, "planner.md"),
        "---\nrole: planning\nskills:\n  - code-factory\n---\n",
    )
    res = run_cli(roles, skills, "--roles")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == ["implementation", "planning"]


def test_resolves_all_real_repository_roles():
    real_roles = os.path.join(REPO_ROOT, "framework", "roles")
    real_skills = os.path.join(REPO_ROOT, "framework", "skills")
    expected_roles = {
        "control-plane": ["house-rules", "settle-question", "deliver-task", "code-factory"],
        "planning": ["deliver-task", "code-factory", "review-structure", "sketch-design"],
        "implementation": ["code-factory", "measure-code", "refactor-code"],
        "reviewer": ["code-factory", "measure-code", "review-structure"],
        "architect": ["settle-question", "deliver-task", "code-factory", "review-structure", "sketch-design"],
        "interlocutor": ["settle-question", "explore-feature", "sketch-design"],
        "deliberation": ["settle-question"],
        "research": ["settle-question"],
    }
    listed = run_cli(real_roles, real_skills, "--roles")
    assert listed.returncode == 0, listed.stderr
    assert set(listed.stdout.splitlines()) == set(expected_roles)

    for role, skill_ids in expected_roles.items():
        res = run_cli(real_roles, real_skills, role)
        assert res.returncode == 0, f"{role}: {res.stderr}"
        expected_paths = [
            os.path.abspath(os.path.join(real_skills, sid, "SKILL.md"))
            for sid in skill_ids
        ]
        assert res.stdout.splitlines() == expected_paths, f"mismatch for {role}"


@pytest.fixture
def wiring(tmp_path):
    tmp = str(tmp_path)
    orch = os.path.join(tmp, "orch")
    roles = os.path.join(orch, "roles")
    skills = os.path.join(orch, "skills")
    bin_dir = os.path.join(tmp, "bin")
    os.makedirs(roles)
    os.makedirs(skills)
    os.makedirs(bin_dir)

    for helper in ("start-agent.sh", "routing_lookup.py", "resolve_skills.py", "check_family.py", "package_file.py"):
        src = os.path.join(HELPERS_DIR, helper)
        dst = os.path.join(roles, helper)
        with open(src, encoding="utf-8") as fh:
            write(dst, fh.read())
        os.chmod(dst, 0o755)

    write(
        os.path.join(roles, "models.yaml"),
        "implementation:\n  provider: test-provider\n  model: test-model\n  thinking: high\n  family: gpt\n"
        "reviewer:\n  provider: test-provider\n  model: test-rev\n  thinking: high\n  family: gpt\n",
    )
    write(
        os.path.join(roles, "executor.md"),
        "---\nrole: implementation\nskills:\n  - deliver-task  # Start, Fix\n  - code-factory\n---\n",
    )
    for sid in ("deliver-task", "code-factory"):
        write(os.path.join(skills, sid, "SKILL.md"), f"# {sid}\n")

    args_log = os.path.join(tmp, "herdr-args.txt")
    fake_herdr = os.path.join(bin_dir, "herdr")
    write(
        fake_herdr,
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "pane" ] && [ "$2" = "get" ]; then exit 0; fi\n'
        'if [ "$1" = "agent" ] && [ "$2" = "start" ]; then\n'
        f'  printf "%s\\n" "$@" > "{args_log}"\n'
        "  exit 0\n"
        "fi\n"
        'if [ "$1" = "agent" ] && [ "$2" = "get" ]; then\n'
        '  printf \'{"result":{"agent":{"agent_session":{"value":"sess-1"}}}}\\n\'\n'
        "  exit 0\n"
        "fi\n"
        "exit 1\n",
    )
    os.chmod(fake_herdr, 0o755)

    fake_pi = os.path.join(bin_dir, "pi")
    write(fake_pi, "#!/usr/bin/env bash\necho ready\n")
    os.chmod(fake_pi, 0o755)

    return SimpleNamespace(
        tmp=tmp,
        roles=roles,
        skills=skills,
        bin=bin_dir,
        args_log=args_log,
    )


def test_start_agent_passes_model_thinking_and_resolved_skill_flags(wiring):
    env = dict(os.environ)
    env["PATH"] = f"{wiring.bin}:{env.get('PATH', '')}"
    res = subprocess.run(
        [os.path.join(wiring.roles, "start-agent.sh"), "implementation", "t1_exec", "p1"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    with open(wiring.args_log, encoding="utf-8") as fh:
        argv = fh.read().splitlines()
    assert argv == [
        "agent",
        "start",
        "t1_exec",
        "--kind",
        "pi",
        "--pane",
        "p1",
        "--",
        "--model",
        "test-provider/test-model",
        "--orch-role",
        "implementation",
        "--thinking",
        "high",
        "--skill",
        os.path.abspath(os.path.join(wiring.skills, "deliver-task", "SKILL.md")),
        "--skill",
        os.path.abspath(os.path.join(wiring.skills, "code-factory", "SKILL.md")),
    ]
    assert "skills=2" in res.stdout


def test_start_agent_fails_closed_when_bound_skill_is_missing(wiring):
    os.remove(os.path.join(wiring.skills, "code-factory", "SKILL.md"))
    env = dict(os.environ)
    env["PATH"] = f"{wiring.bin}:{env.get('PATH', '')}"
    res = subprocess.run(
        [os.path.join(wiring.roles, "start-agent.sh"), "implementation", "t1_exec", "p1"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 2
    assert not os.path.exists(wiring.args_log)


def start_reviewer(wiring, *extra, risk=None):
    repo = os.path.join(wiring.tmp, "repo")
    if risk:
        write(
            os.path.join(repo, ".planning", "ledger", "T1.package.yaml"),
            "id: T1\nobjective: x\nrisk: " + risk + "\nbase: main\nbranch: pkg/T1\n"
            "owned_paths: [a]\ncontract:\n  - {id: C1, claim: c, evidence: e}\n"
            'checks: ["true"]\nreport: /tmp/r.md\nspecs_none: test fixture\n',
        )
    os.makedirs(repo, exist_ok=True)
    write(
        os.path.join(wiring.roles, "reviewer.md"),
        "---\nrole: reviewer\nskills:\n  - deliver-task\n---\n",
    )
    env = dict(os.environ)
    env["PATH"] = f"{wiring.bin}:{env.get('PATH', '')}"
    return subprocess.run(
        [os.path.join(wiring.roles, "start-agent.sh"), "reviewer", "t1_rev", "p1", *extra],
        env=env,
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def test_reviewer_start_needs_a_package_id(wiring):
    res = start_reviewer(wiring)
    assert res.returncode == 2
    assert "package-id" in res.stderr
    assert not os.path.exists(wiring.args_log)


def test_high_risk_same_family_reviewer_refused(wiring):
    res = start_reviewer(wiring, "T1", risk="HIGH")
    assert res.returncode == 2
    assert "equals the executor family" in res.stderr
    assert not os.path.exists(wiring.args_log)


def test_low_risk_same_family_reviewer_starts(wiring):
    res = start_reviewer(wiring, "T1", risk="LOW")
    assert res.returncode == 0, res.stderr
    assert os.path.exists(wiring.args_log)
