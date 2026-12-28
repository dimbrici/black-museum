import pytest

from changekit import (Append, Applier, ChangeSet, FileSystem, History,
                       PreconditionFailed, RecoveryConflict, Rename, Write)
from changekit import status


class Boom(Exception):
    pass


def test_reserved_and_escaping_paths(tmp_path):
    fs = FileSystem(tmp_path)
    for path in (".ck/journal", "../x", "a//b"):
        with pytest.raises(PreconditionFailed):
            Applier(fs).apply(ChangeSet("1", [Write(path, "x")]))


def test_ids_that_prefix_each_other(tmp_path):
    fs = FileSystem(tmp_path)
    for i in ("10", "1"):
        assert Applier(fs).apply(ChangeSet(i, [Write("f" + i, i)])) == "applied"
    assert History(fs).applied() == ["10", "1"]


def test_newlines_and_unicode_survive(tmp_path):
    fs = FileSystem(tmp_path)
    Applier(fs).apply(ChangeSet("1", [Write("f", "é\r\n"), Append("f", "ü\n")]))
    assert fs.read("f") == "é\r\nü\n"


def test_torn_history_write_is_not_recorded(tmp_path):
    fs = FileSystem(tmp_path)
    Applier(fs).apply(ChangeSet("first", [Write("a", "1")]))
    for n in range(1, 100):
        calls = [0]

        def hook(op, path, n=n):
            calls[0] += 1
            if calls[0] == n:
                raise Boom
        broken = FileSystem(tmp_path, fault=hook)
        name = f"cs{n}"
        try:
            Applier(broken).apply(ChangeSet(name, [Write("a", name)]))
        except Exception:
            pass
        applied = History(FileSystem(tmp_path)).applied()
        assert set(applied) <= {"first", *(f"cs{i}" for i in range(1, n + 1))}
        Applier(FileSystem(tmp_path)).recover()
        if not broken._dead:
            break


def test_conflict_lists_every_edited_path(tmp_path):
    fs = FileSystem(tmp_path)
    fs.write("a", "1")
    fs.write("b", "2")

    def hook(op, path):
        if path in ("a", "b"):
            raise Boom
    with pytest.raises(Exception):
        Applier(FileSystem(tmp_path, fault=hook)).apply(
            ChangeSet("1", [Write("a", "x"), Write("b", "y")]))
    fs.write("a", "mine")
    fs.write("b", "also mine")
    with pytest.raises(RecoveryConflict) as err:
        Applier(FileSystem(tmp_path)).recover()
    assert err.value.paths == ["a", "b"]
    assert status.tree(FileSystem(tmp_path)) == {"a": "mine", "b": "also mine"}


def test_rename_keeps_content(tmp_path):
    fs = FileSystem(tmp_path)
    fs.write("x", "data")
    Applier(fs).apply(ChangeSet("1", [Rename("x", "y/z"), Rename("y/z", "x")]))
    assert status.tree(fs) == {"x": "data"}
    assert fs.listdir("") == [".ck", "x"]
