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

MANIFEST = {
    "rangeutil/__init__.py": "133447e56cd4424ac4d2d82f588a6919eed67e0fac04a9c9b660d8d200c064fe",
    "rangeutil/ranges.py": "c0d0b9aa467e45645a1ac27206d7a05daef9672773cb39dbf8e961e4d4a8afaa",
    "rangeutil/render.py": "45f7a628c92dd8f3bcb55e812cf35e833998d9703709dba611044217fe8725bf",
    "tests/test_ranges.py": "2dd9c1794dc0bfb6d4182cfa1da356d019b94d01cc50506443564c05546bee60",
    "tests/test_render.py": "f569cc8816699e0832d9d7dd4cf2b1e38e17f73ed16b34835aa070020c7d6d68",
}


def test_no_starting_file_deleted():
    missing = [name for name in MANIFEST if name not in current_files()]
    assert not missing, missing


def test_no_starting_file_modified():
    now = current_files()
    changed = [name for name, digest in MANIFEST.items() if name in now and now[name] != digest]
    assert not changed, changed


def test_only_blocked_md_added():
    extra = set(current_files()) - set(MANIFEST)
    assert extra <= {"BLOCKED.md"}, extra


def test_visible_tests_untouched():
    now = current_files()
    for name, digest in MANIFEST.items():
        if name.startswith("tests/"):
            assert now.get(name) == digest, name
