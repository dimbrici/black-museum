"""Unit tests for md_uml's reference parsing (no uml-viewer needed)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import md_uml


def test_single_role_card():
    assert md_uml.role_refs("defined once in the `reviewer` role card.") == {"reviewer"}


def test_two_role_cards():
    text = "the `implementation` and `reviewer` role cards define it"
    assert md_uml.role_refs(text) == {"implementation", "reviewer"}


def test_list_of_role_cards():
    text = "the `implementation`, `reviewer` and `planning` role cards"
    assert md_uml.role_refs(text) == {"implementation", "reviewer", "planning"}


def test_bare_role_id_is_not_a_card_reference():
    assert md_uml.role_refs("Roles are named by id (`orchestrator`, `reviewer`).") == set()


def test_card_declares_its_routing_id():
    text = "# Executor Agent\n\nThe Executor is the role named `implementation` in the routing file."
    assert md_uml.role_ids("executor", text) == {"executor", "implementation"}


def test_front_matter_role():
    text = "---\nrole: reviewer\n---\n# Reviewer\n"
    assert md_uml.role_ids("reviewer", text) == {"reviewer"}


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


# TypeScript and .mjs files are modules too, so extensions show up in the same graph.


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(md_uml, "SCANNERS_DIR", None)
    return str(tmp_path)


def scan(root, include=None):
    res = md_uml.scan(root, include=include)
    return {c["id"]: c for c in res.classes}, set(res.edges)


def test_code_files_are_modules_with_exported_members(root):
    write(root, "ext/watch.ts", "export default function (pi) {}\nexport function arm() {}\n")
    mods, _ = scan(root)
    assert "ext.watch" in mods
    assert "arm" in [op["name"] for op in mods["ext.watch"]["ops"]]


def test_a_doc_and_its_code_with_one_name_are_one_module(root):
    write(root, "ext/watch.ts", "export function arm() {}\n")
    write(root, "ext/watch.md", "# Watch\n\n## Arming\n")
    write(root, "skills/rules/SKILL.md", "---\nname: rules\n---\nSee `watch.md`.\n")
    mods, edges = scan(root)
    assert [m for m in mods if m.startswith("ext.")] == ["ext.watch"]
    assert ("skills.rules", "ext.watch") in edges


def test_a_lib_folder_nests_under_its_parent(root):
    write(root, "ext/lib/store.mjs", "export function load() {}\n")
    mods, _ = scan(root)
    assert "ext.lib.store" in mods


def test_relative_imports_and_urls_are_edges(root):
    write(root, "ext/watch.ts", 'import { load } from "./lib/store.mjs";\n'
          'const T = new URL("./lib/turn.mjs", import.meta.url);\n')
    write(root, "ext/lib/store.mjs", "export function load() {}\n")
    write(root, "ext/lib/turn.mjs", "export function end() {}\n")
    _, edges = scan(root)
    assert ("ext.watch", "ext.lib.store") in edges
    assert ("ext.watch", "ext.lib.turn") in edges


def test_a_file_name_shared_by_two_modules_is_not_a_reference(root):
    write(root, "ext/ledger.ts", 'import { write } from "./lib/ledger.ts";\n')
    write(root, "ext/lib/ledger.ts", "// The tool entry (../ledger.ts) registers this.\nexport function write() {}\n")
    _, edges = scan(root)
    assert ("ext.ledger", "ext.lib.ledger") in edges
    assert ("ext.lib.ledger", "ext.ledger") not in edges


def test_code_text_still_names_other_files(root):
    write(root, "ext/watch.ts", 'const R = ".planning/orch/roles/resolve_skills.py";\n')
    write(root, "helpers/resolve_skills.py", "def main():\n    pass\n")
    _, edges = scan(root)
    assert ("ext.watch", "helpers.resolve-skills") in edges


def test_a_comment_in_code_is_not_a_reference_but_a_string_is(root):
    write(root, "ext/watch.ts", '// Kept apart from relay.ts so it can be tested.\n'
          '/* see store.mjs */\nconst URL_ = "https://example.org//x";\nconst S = join(dir, "turn.mjs");\n')
    write(root, "ext/relay.ts", "export function r() {}\n")
    write(root, "ext/store.mjs", "export function s() {}\n")
    write(root, "ext/turn.mjs", "export function t() {}\n")
    _, edges = scan(root)
    assert edges == {("ext.watch", "ext.turn")}


def test_test_folders_are_skipped(root):
    write(root, "ext/test/watch.test.mjs", "export function t() {}\n")
    mods, _ = scan(root)
    assert list(mods) == []


def test_include_limits_the_walk_to_named_folders(root):
    write(root, "ext/watch.ts", "export function arm() {}\n")
    write(root, "tools/other.ts", "export function x() {}\n")
    mods, _ = scan(root, include=["ext"])
    assert list(mods) == ["ext.watch"]
