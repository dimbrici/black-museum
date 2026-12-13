"""Unit tests for md_uml's reference parsing (no uml-viewer needed)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import md_uml


class RoleRefs(unittest.TestCase):
    def test_single_role_card(self):
        self.assertEqual(md_uml.role_refs("defined once in the `reviewer` role card."), {"reviewer"})

    def test_two_role_cards(self):
        text = "the `implementation` and `reviewer` role cards define it"
        self.assertEqual(md_uml.role_refs(text), {"implementation", "reviewer"})

    def test_list_of_role_cards(self):
        text = "the `implementation`, `reviewer` and `planning` role cards"
        self.assertEqual(md_uml.role_refs(text), {"implementation", "reviewer", "planning"})

    def test_bare_role_id_is_not_a_card_reference(self):
        self.assertEqual(md_uml.role_refs("Roles are named by id (`orchestrator`, `reviewer`)."), set())


class RoleIds(unittest.TestCase):
    def test_card_declares_its_routing_id(self):
        text = "# Executor Agent\n\nThe Executor is the role named `implementation` in the routing file."
        self.assertEqual(md_uml.role_ids("executor", text), {"executor", "implementation"})

    def test_front_matter_role(self):
        text = "---\nrole: reviewer\n---\n# Reviewer\n"
        self.assertEqual(md_uml.role_ids("reviewer", text), {"reviewer"})


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class CodeModules(unittest.TestCase):
    """TypeScript and .mjs files are modules too, so extensions show up in the same graph."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        md_uml.SCANNERS_DIR = None

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self, include=None):
        res = md_uml.scan(self.root, include=include)
        return {c["id"]: c for c in res.classes}, set(res.edges)

    def test_code_files_are_modules_with_exported_members(self):
        write(self.root, "ext/watch.ts", "export default function (pi) {}\nexport function arm() {}\n")
        mods, _ = self.scan()
        self.assertIn("ext.watch", mods)
        self.assertIn("arm", [op["name"] for op in mods["ext.watch"]["ops"]])

    def test_a_doc_and_its_code_with_one_name_are_one_module(self):
        write(self.root, "ext/watch.ts", "export function arm() {}\n")
        write(self.root, "ext/watch.md", "# Watch\n\n## Arming\n")
        write(self.root, "skills/rules/SKILL.md", "---\nname: rules\n---\nSee `watch.md`.\n")
        mods, edges = self.scan()
        self.assertEqual([m for m in mods if m.startswith("ext.")], ["ext.watch"])
        self.assertIn(("skills.rules", "ext.watch"), edges)

    def test_a_lib_folder_nests_under_its_parent(self):
        write(self.root, "ext/lib/store.mjs", "export function load() {}\n")
        mods, _ = self.scan()
        self.assertIn("ext.lib.store", mods)

    def test_relative_imports_and_urls_are_edges(self):
        write(self.root, "ext/watch.ts", 'import { load } from "./lib/store.mjs";\n'
              'const T = new URL("./lib/turn.mjs", import.meta.url);\n')
        write(self.root, "ext/lib/store.mjs", "export function load() {}\n")
        write(self.root, "ext/lib/turn.mjs", "export function end() {}\n")
        _, edges = self.scan()
        self.assertIn(("ext.watch", "ext.lib.store"), edges)
        self.assertIn(("ext.watch", "ext.lib.turn"), edges)

    def test_a_file_name_shared_by_two_modules_is_not_a_reference(self):
        write(self.root, "ext/ledger.ts", 'import { write } from "./lib/ledger.ts";\n')
        write(self.root, "ext/lib/ledger.ts", "// The tool entry (../ledger.ts) registers this.\nexport function write() {}\n")
        _, edges = self.scan()
        self.assertIn(("ext.ledger", "ext.lib.ledger"), edges)
        self.assertNotIn(("ext.lib.ledger", "ext.ledger"), edges)

    def test_code_text_still_names_other_files(self):
        write(self.root, "ext/watch.ts", 'const R = ".planning/orch/roles/resolve_skills.py";\n')
        write(self.root, "helpers/resolve_skills.py", "def main():\n    pass\n")
        _, edges = self.scan()
        self.assertIn(("ext.watch", "helpers.resolve-skills"), edges)

    def test_a_comment_in_code_is_not_a_reference_but_a_string_is(self):
        write(self.root, "ext/watch.ts", '// Kept apart from relay.ts so it can be tested.\n'
              '/* see store.mjs */\nconst URL_ = "https://example.org//x";\nconst S = join(dir, "turn.mjs");\n')
        write(self.root, "ext/relay.ts", "export function r() {}\n")
        write(self.root, "ext/store.mjs", "export function s() {}\n")
        write(self.root, "ext/turn.mjs", "export function t() {}\n")
        _, edges = self.scan()
        self.assertEqual(edges, {("ext.watch", "ext.turn")})

    def test_test_folders_are_skipped(self):
        write(self.root, "ext/test/watch.test.mjs", "export function t() {}\n")
        mods, _ = self.scan()
        self.assertEqual(list(mods), [])

    def test_include_limits_the_walk_to_named_folders(self):
        write(self.root, "ext/watch.ts", "export function arm() {}\n")
        write(self.root, "tools/other.ts", "export function x() {}\n")
        mods, _ = self.scan(include=["ext"])
        self.assertEqual(list(mods), ["ext.watch"])


if __name__ == "__main__":
    unittest.main()
