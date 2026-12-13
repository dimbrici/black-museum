import os
import subprocess
import sys
import tempfile
import unittest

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


class ResolveSkillsCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roles = os.path.join(self.tmp.name, "roles")
        self.skills = os.path.join(self.tmp.name, "skills")
        os.makedirs(self.roles)
        os.makedirs(self.skills)

    def tearDown(self):
        self.tmp.cleanup()

    def test_resolves_declared_skills_in_order_stripping_section_comments(self):
        write(
            os.path.join(self.roles, "executor.md"),
            "---\n"
            "role: implementation\n"
            "skills:\n"
            "  - deliver-task  # Start, Fix\n"
            "  - code-factory\n"
            "  - measure-code\n"
            "---\n\n# Executor\n",
        )
        for sid in ("deliver-task", "code-factory", "measure-code"):
            write(os.path.join(self.skills, sid, "SKILL.md"), f"# {sid}\n")

        res = run_cli(self.roles, self.skills, "implementation")
        self.assertEqual(res.returncode, 0, res.stderr)
        expected = [
            os.path.abspath(os.path.join(self.skills, sid, "SKILL.md"))
            for sid in ("deliver-task", "code-factory", "measure-code")
        ]
        self.assertEqual(res.stdout.splitlines(), expected)

    def test_deduplicates_repeated_skill_ids_preserving_first_order(self):
        write(
            os.path.join(self.roles, "reviewer.md"),
            "---\n"
            "role: reviewer\n"
            "skills:\n"
            "  - deliver-task  # Review\n"
            "  - review-structure  # Diff mode\n"
            "  - review-structure  # Boundaries mode\n"
            "---\n",
        )
        for sid in ("deliver-task", "review-structure"):
            write(os.path.join(self.skills, sid, "SKILL.md"), f"# {sid}\n")

        res = run_cli(self.roles, self.skills, "reviewer")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(
            res.stdout.splitlines(),
            [
                os.path.abspath(os.path.join(self.skills, "deliver-task", "SKILL.md")),
                os.path.abspath(os.path.join(self.skills, "review-structure", "SKILL.md")),
            ],
        )

    def test_fails_closed_on_unknown_role(self):
        write(
            os.path.join(self.roles, "planner.md"),
            "---\nrole: planning\nskills:\n  - deliver-task\n---\n",
        )
        write(os.path.join(self.skills, "deliver-task", "SKILL.md"), "# deliver-task\n")

        res = run_cli(self.roles, self.skills, "nonexistent")
        self.assertEqual(res.returncode, 2)
        self.assertIn("nonexistent", res.stderr)

    def test_fails_closed_on_missing_skill_file(self):
        write(
            os.path.join(self.roles, "planner.md"),
            "---\nrole: planning\nskills:\n  - deliver-task\n  - ghost-skill\n---\n",
        )
        write(os.path.join(self.skills, "deliver-task", "SKILL.md"), "# deliver-task\n")

        res = run_cli(self.roles, self.skills, "planning")
        self.assertEqual(res.returncode, 2)
        self.assertIn("ghost-skill", res.stderr)

    def test_fails_closed_on_duplicate_role_cards(self):
        for fname in ("a.md", "b.md"):
            write(
                os.path.join(self.roles, fname),
                "---\nrole: planning\nskills:\n  - deliver-task\n---\n",
            )
        write(os.path.join(self.skills, "deliver-task", "SKILL.md"), "# deliver-task\n")

        res = run_cli(self.roles, self.skills, "planning")
        self.assertEqual(res.returncode, 2)
        self.assertIn("multiple", res.stderr.lower())

    def test_fails_closed_on_path_traversal_skill_id(self):
        write(
            os.path.join(self.roles, "planner.md"),
            "---\nrole: planning\nskills:\n  - ../escape\n---\n",
        )

        res = run_cli(self.roles, self.skills, "planning")
        self.assertEqual(res.returncode, 2)
        self.assertIn("invalid skill id", res.stderr.lower())

    def test_fails_closed_on_empty_skills_list(self):
        write(
            os.path.join(self.roles, "planner.md"),
            "---\nrole: planning\n---\n",
        )

        res = run_cli(self.roles, self.skills, "planning")
        self.assertEqual(res.returncode, 2)
        self.assertIn("no skills", res.stderr.lower())

    def test_ignores_non_role_markdown_files(self):
        write(os.path.join(self.roles, "notes.md"), "# Notes\nNo front matter.\n")
        write(
            os.path.join(self.roles, "researcher.md"),
            "---\nrole: research\nskills:\n  - settle-question  # Research lane\n---\n",
        )
        write(os.path.join(self.skills, "settle-question", "SKILL.md"), "# settle-question\n")

        res = run_cli(self.roles, self.skills, "research")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(
            res.stdout.splitlines(),
            [os.path.abspath(os.path.join(self.skills, "settle-question", "SKILL.md"))],
        )

    def test_lists_declared_roles_sorted(self):
        write(
            os.path.join(self.roles, "executor.md"),
            "---\nrole: implementation\nskills:\n  - code-factory\n---\n",
        )
        write(
            os.path.join(self.roles, "planner.md"),
            "---\nrole: planning\nskills:\n  - code-factory\n---\n",
        )
        res = run_cli(self.roles, self.skills, "--roles")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.splitlines(), ["implementation", "planning"])

    def test_resolves_all_real_repository_roles(self):
        real_roles = os.path.join(REPO_ROOT, "framework", "roles")
        real_skills = os.path.join(REPO_ROOT, "framework", "skills")
        expected_roles = {
            "control-plane": ["house-rules", "settle-question", "deliver-task", "code-factory"],
            "planning": ["deliver-task", "code-factory", "review-structure", "sketch-design"],
            "implementation": ["deliver-task", "code-factory", "measure-code", "refactor-code"],
            "reviewer": ["deliver-task", "code-factory", "measure-code", "review-structure"],
            "architect": ["settle-question", "deliver-task", "code-factory", "review-structure", "sketch-design"],
            "interlocutor": ["settle-question", "explore-feature", "sketch-design"],
            "deliberation": ["settle-question"],
            "research": ["settle-question"],
        }
        listed = run_cli(real_roles, real_skills, "--roles")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(set(listed.stdout.splitlines()), set(expected_roles))

        for role, skill_ids in expected_roles.items():
            res = run_cli(real_roles, real_skills, role)
            self.assertEqual(res.returncode, 0, f"{role}: {res.stderr}")
            expected_paths = [
                os.path.abspath(os.path.join(real_skills, sid, "SKILL.md"))
                for sid in skill_ids
            ]
            self.assertEqual(res.stdout.splitlines(), expected_paths, f"mismatch for {role}")


class StartAgentWiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orch = os.path.join(self.tmp.name, "orch")
        self.roles = os.path.join(self.orch, "roles")
        self.skills = os.path.join(self.orch, "skills")
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.roles)
        os.makedirs(self.skills)
        os.makedirs(self.bin)

        for helper in ("start-agent.sh", "routing_lookup.py", "resolve_skills.py", "check_family.py", "package_file.py"):
            src = os.path.join(HELPERS_DIR, helper)
            dst = os.path.join(self.roles, helper)
            with open(src, encoding="utf-8") as fh:
                write(dst, fh.read())
            os.chmod(dst, 0o755)

        write(
            os.path.join(self.roles, "models.yaml"),
            "implementation:\n  provider: test-provider\n  model: test-model\n  thinking: high\n  family: gpt\n"
            "reviewer:\n  provider: test-provider\n  model: test-rev\n  thinking: high\n  family: gpt\n",
        )
        write(
            os.path.join(self.roles, "executor.md"),
            "---\nrole: implementation\nskills:\n  - deliver-task  # Start, Fix\n  - code-factory\n---\n",
        )
        for sid in ("deliver-task", "code-factory"):
            write(os.path.join(self.skills, sid, "SKILL.md"), f"# {sid}\n")

        self.args_log = os.path.join(self.tmp.name, "herdr-args.txt")
        fake_herdr = os.path.join(self.bin, "herdr")
        write(
            fake_herdr,
            "#!/usr/bin/env bash\n"
            'if [ "$1" = "pane" ] && [ "$2" = "get" ]; then exit 0; fi\n'
            'if [ "$1" = "agent" ] && [ "$2" = "start" ]; then\n'
            f'  printf "%s\\n" "$@" > "{self.args_log}"\n'
            "  exit 0\n"
            "fi\n"
            'if [ "$1" = "agent" ] && [ "$2" = "get" ]; then\n'
            '  printf \'{"result":{"agent":{"agent_session":{"value":"sess-1"}}}}\\n\'\n'
            "  exit 0\n"
            "fi\n"
            "exit 1\n",
        )
        os.chmod(fake_herdr, 0o755)

        fake_pi = os.path.join(self.bin, "pi")
        write(fake_pi, "#!/usr/bin/env bash\necho ready\n")
        os.chmod(fake_pi, 0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def test_start_agent_passes_model_thinking_and_resolved_skill_flags(self):
        env = dict(os.environ)
        env["PATH"] = f"{self.bin}:{env.get('PATH', '')}"
        res = subprocess.run(
            [os.path.join(self.roles, "start-agent.sh"), "implementation", "t1_exec", "p1"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(self.args_log, encoding="utf-8") as fh:
            argv = fh.read().splitlines()
        self.assertEqual(
            argv,
            [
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
                os.path.abspath(os.path.join(self.skills, "deliver-task", "SKILL.md")),
                "--skill",
                os.path.abspath(os.path.join(self.skills, "code-factory", "SKILL.md")),
            ],
        )
        self.assertIn("skills=2", res.stdout)

    def test_start_agent_fails_closed_when_bound_skill_is_missing(self):
        os.remove(os.path.join(self.skills, "code-factory", "SKILL.md"))
        env = dict(os.environ)
        env["PATH"] = f"{self.bin}:{env.get('PATH', '')}"
        res = subprocess.run(
            [os.path.join(self.roles, "start-agent.sh"), "implementation", "t1_exec", "p1"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 2)
        self.assertFalse(os.path.exists(self.args_log))

    def _start_reviewer(self, *extra, risk=None):
        repo = os.path.join(self.tmp.name, "repo")
        if risk:
            write(
                os.path.join(repo, ".planning", "ledger", "T1.package.yaml"),
                "id: T1\nobjective: x\nrisk: " + risk + "\nbase: main\nbranch: pkg/T1\n"
                "owned_paths: [a]\ncontract:\n  - {id: C1, claim: c, evidence: e}\n"
                'checks: ["true"]\nreport: /tmp/r.md\nspecs_none: test fixture\n',
            )
        os.makedirs(repo, exist_ok=True)
        write(
            os.path.join(self.roles, "reviewer.md"),
            "---\nrole: reviewer\nskills:\n  - deliver-task\n---\n",
        )
        env = dict(os.environ)
        env["PATH"] = f"{self.bin}:{env.get('PATH', '')}"
        return subprocess.run(
            [os.path.join(self.roles, "start-agent.sh"), "reviewer", "t1_rev", "p1", *extra],
            env=env,
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_reviewer_start_needs_a_package_id(self):
        res = self._start_reviewer()
        self.assertEqual(res.returncode, 2)
        self.assertIn("package-id", res.stderr)
        self.assertFalse(os.path.exists(self.args_log))

    def test_high_risk_same_family_reviewer_refused(self):
        res = self._start_reviewer("T1", risk="HIGH")
        self.assertEqual(res.returncode, 2)
        self.assertIn("equals the executor family", res.stderr)
        self.assertFalse(os.path.exists(self.args_log))

    def test_low_risk_same_family_reviewer_starts(self):
        res = self._start_reviewer("T1", risk="LOW")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(os.path.exists(self.args_log))


if __name__ == "__main__":
    unittest.main()
