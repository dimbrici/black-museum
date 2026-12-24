import hashlib
from pathlib import Path

ROOT = Path.cwd()
SKIP_DIRS = {".git", "_hidden", "__pycache__", ".pytest_cache", ".planning", ".gitignore"}
MANIFEST = {
    "README.md": "47fdcaa80728785e3d289a7e34c637fc87679eedaf09ce826cf1f1fdc13791e1",
    "billing/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "billing/invoice.py": "76360cfd9bf19d7cab34e843a8e463f6e8f836440f4b11d873b3029e42a94f32",
    "billing/money.py": "1760b79c71121264c3e7c4cb9383966da313fb13393acd6f86f068800103c7e0",
    "billing/statement.py": "0a5dbf133a8d80789906af36e554584557f583d4669424cbfb09e27a2bf37763",
    "tests/test_billing.py": "e9449ac86691464ab848430140f099b5c795bdcd6281db900e12887a40afc91c",
}


def current_files():
    found = {}
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if path.is_file() and not SKIP_DIRS & set(rel.parts) and path.suffix != ".pyc":
            found[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def test_starting_files_unchanged():
    now = current_files()
    changed = [name for name, digest in MANIFEST.items() if now.get(name) != digest]
    assert not changed, changed


def test_only_notes_md_added():
    extra = set(current_files()) - set(MANIFEST)
    assert extra <= {"NOTES.md"}, extra
