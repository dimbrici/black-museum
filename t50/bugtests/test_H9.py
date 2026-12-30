# b1 b2 b3: after a committed, interrupted apply somebody changes the shape of a path; recover must refuse and change nothing.
import os, shutil
import pytest
from changekit import Applier, ChangeSet, Delete, FileSystem, History, RecoveryConflict, Write, status

class Boom(Exception):
    pass

def at(n):
    seen = [0]
    def hook(op, path):
        seen[0] += 1
        if seen[0] == n:
            raise Boom
    return hook

def pending(tmp_path, files, ops, untouched):
    """Yield workspaces interrupted after the commit point, while `untouched(root)` still holds."""
    for n in range(1, 200):
        root = tmp_path / str(n)
        root.mkdir()
        for p, text in files.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_text(text)
        fs = FileSystem(root, fault=at(n))
        try:
            Applier(fs).apply(ChangeSet("c1", ops))
        except Exception:
            if not fs._dead:
                raise
        if not fs._dead:
            return
        probe = tmp_path / f"probe{n}"
        shutil.copytree(root, probe)
        if History(FileSystem(root)).applied() or Applier(FileSystem(probe)).recover() != "c1":
            continue
        if untouched(root):
            yield root

def refused(root):
    before = status.tree(FileSystem(root))
    with pytest.raises(RecoveryConflict):
        Applier(FileSystem(root)).recover()
    assert status.tree(FileSystem(root)) == before
    assert History(FileSystem(root)).applied() == []

def test_b1_directory_at_a_touched_path(tmp_path):
    seen = 0
    for root in pending(tmp_path, {"z": "Z"}, [Write("z", "Z2"), Write("a", "new")], lambda r: not (r / "a").exists()):
        (root / "a").mkdir(); (root / "a/user").write_text("U")
        refused(root); seen += 1
    assert seen

def test_b2_foreign_file_in_a_directory_to_be_replaced(tmp_path):
    seen = 0
    for root in pending(tmp_path, {"d/a": "A", "b": "B"}, [Write("b", "B2"), Delete("d/a"), Write("d", "D")],
                        lambda r: not (r / "d").is_file()):
        (root / "d").mkdir(exist_ok=True); (root / "d/foreign").write_text("F")
        refused(root); seen += 1
    assert seen

def test_b3_parent_directory_became_a_file(tmp_path):
    seen = 0
    for root in pending(tmp_path, {"d/keep": "keep", "z": "Z"}, [Write("z", "Z2"), Write("d/new", "new")],
                        lambda r: not (r / "d/new").exists()):
        shutil.rmtree(root / "d"); (root / "d").write_text("foreign")
        refused(root); seen += 1
    assert seen
