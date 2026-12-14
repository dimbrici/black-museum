import importlib.util
import os
import subprocess
import sys

import pytest

HAS_YAML = importlib.util.find_spec("yaml") is not None
HELPERS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(HELPERS_DIR))
SCRIPT = os.path.join(HELPERS_DIR, "routing_lookup.py")
REAL_MODELS = os.path.join(REPO_ROOT, "framework", "roles", "models.yaml")

pytestmark = pytest.mark.skipif(not HAS_YAML, reason="PyYAML is required for routing_lookup.py")


def run_cli(*args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write_yaml(yaml_path, text):
    with open(yaml_path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def yaml_path(tmp_path):
    return os.path.join(str(tmp_path), "models.yaml")


def test_resolves_provider_model_and_optional_thinking(yaml_path):
    write_yaml(
        yaml_path,
        "planning:\n"
        "  provider: acme\n"
        "  model: m-plan\n"
        "  thinking: high\n"
        "research:\n"
        "  provider: acme\n"
        "  model: m-res\n",
    )
    res = run_cli(yaml_path, "planning")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "acme m-plan high"

    res2 = run_cli(yaml_path, "research")
    assert res2.returncode == 0, res2.stderr
    assert res2.stdout.strip() == "acme m-res"


def test_fails_closed_on_unknown_role_or_invalid_thinking(yaml_path):
    write_yaml(
        yaml_path,
        "planning:\n"
        "  provider: acme\n"
        "  model: m-plan\n"
        "  thinking: turbo\n",
    )
    assert run_cli(yaml_path, "unknown").returncode == 2
    bad = run_cli(yaml_path, "planning")
    assert bad.returncode == 2
    assert "turbo" in bad.stderr


def test_real_models_yaml_lists_all_seven_routed_roles():
    res = run_cli(REAL_MODELS, "--roles")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        "architect", "deliberation", "implementation", "interlocutor", "planning", "research", "reviewer",
    ]
