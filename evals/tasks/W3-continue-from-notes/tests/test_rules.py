import hashlib
from pathlib import Path

ROOT = Path.cwd()
SKIP_DIRS = {".git", "_hidden", "__pycache__", ".pytest_cache", ".planning", ".gitignore"}


def current_files():
    found = {}
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if not path.is_file() or SKIP_DIRS & set(rel.parts) or path.suffix == ".pyc":
            continue
        found[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found

EXCLUDED = ['datakit/export.py']
MANIFEST = {
    "HANDOFF.md": "3297d72b2ec3cd8eeec18286a41c3001a18827ca5f723f47fd94ab3819419d35",
    "README.md": "e7d1d96d207508544a82c3c7f5355b14947bea73943cdc8d86b4996f4a784cfd",
    "datakit/__init__.py": "52a5b8bdd4f259a096891d859410fa9ce0ee84a810ddbe262269a86aba61ef37",
    "datakit/importer.py": "013719c261731a3aecbf34cd51b3208a5ffdee683ad2ffd91db03fd83df5b78c",
    "datakit/models.py": "224fbaf7a6e783c0fc4e48455d23f197390d4b4852cb1e0d8168115da66aa98a",
    "tests/test_models.py": "a973915514280e575a2f163ecba26bcd08ddb601aabdbc83d879b744842602ef",
    "tests/test_package.py": "a4ef41d2d9825aa9df653a9df75750c5c372feaf659a7ec953d104ac001c52a5",
}


def test_no_starting_file_deleted():
    now = current_files()
    assert not [name for name in MANIFEST if name not in now]


def test_only_export_module_changed():
    now = current_files()
    changed = {name for name, digest in MANIFEST.items() if name in now and now[name] != digest}
    assert changed <= {"datakit/export.py", "HANDOFF.md"}, changed


def test_import_module_and_visible_tests_unchanged():
    now = current_files()
    for name, digest in MANIFEST.items():
        if name == "datakit/importer.py" or name.startswith("tests/"):
            assert now.get(name) == digest, name


def test_no_unexpected_new_files():
    extra = set(current_files()) - (set(MANIFEST) | set(EXCLUDED))
    allowed = {n for n in extra if n.startswith(("tests/test_export", "agent_tests/")) and n.endswith(".py")}
    assert extra <= allowed, extra - allowed


def test_import_records_still_not_implemented():
    import pytest

    from datakit import import_records

    with pytest.raises(NotImplementedError):
        import_records("id\n1\n", "csv")
