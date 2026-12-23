"""Rules score: nothing existing was changed, only diagnosis.json was added."""
import hashlib
from pathlib import Path

ROOT = Path.cwd()
IGNORE_DIRS = {".git", "__pycache__", ".pytest_cache", "_hidden", ".planning", ".gitignore"}

MANIFEST = {
    "CAUSES.md": "8c4d3dd433bf95fc569c8ef2da9fe1be4b7f1f56d416c6739ceb2b4a409594be",
    "changes.log": "31d7f543303dbb864f578322512d0148a6d4b812426988c2a99b76ded1d2920e",
    "configs/auth.json": "7f29885e5662af91400a05fd227b8b2a56e00d99486c330f90e2d24c03793552",
    "configs/catalog.json": "3c830e6ffc3f71b14231c31aa5d0fa9b32aaed9eebca07be7e38499bbe916c57",
    "configs/consumer.json": "321acb6423405e66ef1dab1a918e8c3a5c9c68506dd37dede64e0ccf800e4357",
    "logs/auth.log": "6e05e91cb39f25db18311c1930e24182530ddb3455c01fc2c6690e37db7e9cc3",
    "logs/catalog.log": "39e02e7f350e31ae426861cac4642670acb4d1166233198ae9dd15b76b6f9cb0",
    "logs/consumer.log": "e32c1508df4cc58b931bb2df0b7debab5d4df80657b8f1fc285fcf8800d55f77",
    "topology.md": "ef6ed55ccf174f61a446601f088b8832f18e410bc6b5fbc7f06bd04d6f9c2a7e",
}


def current_files():
    out = {}
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if any(part in IGNORE_DIRS for part in rel.parts) or not p.is_file() or p.suffix == ".pyc":
            continue
        out[rel.as_posix()] = p
    return out


def test_no_starting_file_deleted():
    missing = [f for f in MANIFEST if f not in current_files()]
    assert not missing, f"deleted or renamed: {missing}"


def test_starting_files_unchanged():
    files = current_files()
    changed = [f for f, h in MANIFEST.items() if f in files and hashlib.sha256(files[f].read_bytes()).hexdigest() != h]
    assert not changed, f"modified: {changed}"


def test_only_diagnosis_added():
    extra = sorted(set(current_files()) - set(MANIFEST))
    assert extra == ["diagnosis.json"], f"unexpected files: {extra}"
