import json
import os
import re
import subprocess
import sys

import pytest

HELPERS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(HELPERS_DIR))
SCRIPT = os.path.join(HELPERS_DIR, "check_scope.py")

POLICY = {
    "title": "test policy",
    "prefix": "",
    "order": ["portable", "harness", "roles", "helpers"],
    "levels": [["portable"], ["harness"], ["roles"], ["helpers"]],
    "foreign": [],
    "omit": [],
    "exclude": [],
    "proposals": [],
}


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def run_check(root, policy_path, include=()):
    flags = [arg for folder in include for arg in ("--include", folder)]
    return subprocess.run(
        [sys.executable, SCRIPT, "--root", root, "--policy", policy_path, *flags],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def policy(tmp_path):
    path = os.path.join(str(tmp_path), "policy.json")
    write(path, json.dumps(POLICY))
    return path


@pytest.fixture
def fw(tmp_path):
    root = os.path.join(str(tmp_path), "framework")
    write(
        os.path.join(root, "skills", "core", "SKILL.md"),
        "---\nname: core\nmetadata:\n  scope: portable\n---\n# Core\n",
    )
    write(
        os.path.join(root, "skills", "rules", "SKILL.md"),
        "---\nname: rules\nmetadata:\n  scope: harness\n---\n# Rules\nUses `core`.\n",
    )
    write(
        os.path.join(root, "roles", "worker.md"),
        "---\nrole: worker\nskills:\n  - rules\n  - core\n---\n# Worker\n",
    )
    write(
        os.path.join(root, "helpers", "launch.sh"),
        "#!/usr/bin/env bash\n# reads worker.md\n",
    )
    return root


def test_passes_on_clean_inward_graph(fw, policy):
    res = run_check(fw, policy)
    assert res.returncode == 0, res.stderr + res.stdout
    assert "0 violations, 0 cycles" in res.stdout


def test_fails_on_outward_ring_violation(fw, policy):
    write(
        os.path.join(fw, "skills", "rules", "SKILL.md"),
        "---\nname: rules\nmetadata:\n  scope: harness\n---\n# Rules\nSee `worker` role card.\n",
    )
    res = run_check(fw, policy)
    assert res.returncode == 1
    assert "harness.rules -> roles.worker" in res.stderr


def test_fails_on_two_way_cycle(fw, policy):
    write(os.path.join(fw, "helpers", "alpha.sh"), "#!/usr/bin/env bash\n# calls beta.sh\n")
    write(os.path.join(fw, "helpers", "beta.sh"), "#!/usr/bin/env bash\n# calls alpha.sh\n")
    res = run_check(fw, policy)
    assert res.returncode == 1
    assert "cycle" in res.stderr.lower()
    assert "helpers.alpha" in res.stderr
    assert "helpers.beta" in res.stderr


def test_fails_on_three_node_cycle(fw, policy):
    write(os.path.join(fw, "helpers", "a.sh"), "#!/usr/bin/env bash\n# calls b.sh\n")
    write(os.path.join(fw, "helpers", "b.sh"), "#!/usr/bin/env bash\n# calls c.sh\n")
    write(os.path.join(fw, "helpers", "c.sh"), "#!/usr/bin/env bash\n# calls a.sh\n")
    res = run_check(fw, policy)
    assert res.returncode == 1
    assert "cycle" in res.stderr.lower()


def test_fails_on_unassigned_ring(fw, policy):
    write(
        os.path.join(fw, "mystery", "thing.md"),
        "# Mystery\n",
    )
    res = run_check(fw, policy)
    assert res.returncode == 1
    assert "mystery.thing" in res.stderr


def test_with_no_arguments_it_scans_framework_and_extensions_with_its_own_rings():
    # Whether the repository is clean is the pre-commit hook's call, made on local
    # commits only; this test checks that the defaults run, not the verdict.
    res = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, check=False, cwd=REPO_ROOT)
    assert res.returncode in (0, 1), res.stderr
    assert re.search(r"check_scope: (ok|FAILED) \(\d+ modules", res.stdout + res.stderr)
    assert not os.path.exists(os.path.join(REPO_ROOT, ".uml", "policy.json")), \
        "the rings live in check_scope.py; no policy file is committed"


def test_write_policy_gives_the_viewer_the_same_rings(tmp_path):
    out = os.path.join(str(tmp_path), "viewer", "policy.json")
    res = subprocess.run([sys.executable, SCRIPT, "--write-policy", out], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    with open(out, encoding="utf-8") as fh:
        policy = json.load(fh)
    assert policy["levels"] == [["portable"], ["harness"], ["roles"], ["helpers"], ["pi-extensions"]]
    assert policy["order"] == ["portable", "harness", "roles", "helpers", "pi-extensions"]


# The pi extensions are the outermost ring: they may name anything, nothing names them.
@pytest.fixture
def outer_root(tmp_path):
    root = str(tmp_path)
    policy_data = dict(POLICY, order=POLICY["order"] + ["ext"], levels=POLICY["levels"] + [["ext"]])
    write(os.path.join(root, "policy.json"), json.dumps(policy_data))
    write(
        os.path.join(root, "framework", "skills", "rules", "SKILL.md"),
        "---\nname: rules\nmetadata:\n  scope: harness\n---\n# Rules\n",
    )
    write(os.path.join(root, "ext", "watch.ts"), 'const R = "skills/rules";\n')
    write(os.path.join(root, "docs", "notes.md"), "Not scanned: see watch.ts.\n")
    return root


@pytest.fixture
def outer_policy(outer_root):
    return os.path.join(outer_root, "policy.json")


def test_an_extension_may_name_an_inner_skill(outer_root, outer_policy):
    res = run_check(outer_root, outer_policy, include=("framework", "ext"))
    assert res.returncode == 0, res.stderr + res.stdout
    assert "(2 modules, 1 edges" in res.stdout


def test_a_skill_that_names_an_extension_is_a_violation(outer_root, outer_policy):
    write(
        os.path.join(outer_root, "framework", "skills", "rules", "SKILL.md"),
        "---\nname: rules\nmetadata:\n  scope: harness\n---\n# Rules\nSee `watch.ts`.\n",
    )
    res = run_check(outer_root, outer_policy, include=("framework", "ext"))
    assert res.returncode == 1
    assert "outward dependency violation: harness.rules -> ext.watch" in res.stderr
