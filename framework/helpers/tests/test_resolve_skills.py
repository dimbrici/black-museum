import os
import subprocess
import sys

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
    path = tmp_path / "roles"
    path.mkdir()
    return str(path)


@pytest.fixture
def skills(tmp_path):
    path = tmp_path / "skills"
    path.mkdir()
    return str(path)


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
    assert res.stdout.splitlines() == [os.path.abspath(os.path.join(skills, "settle-question", "SKILL.md"))]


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
        "research": ["settle-question", "check-drift"],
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
