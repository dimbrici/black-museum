import os

import pytest

from changekit import (Append, Applier, ChangeSet, Delete, FileSystem,
                       History, PreconditionFailed, RecoveryConflict, Rename,
                       Write, status)


class Boom(Exception):
    pass


def crash_at(n):
    seen = [0]

    def hook(op, path):
        seen[0] += 1
        if seen[0] == n:
            raise Boom(f"{op} {path}")
    return hook


def setup(root, files):
    os.makedirs(root)
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", newline="") as fh:
            fh.write(text)
    return str(root)


def files_of(root):
    return status.tree(FileSystem(root))


def dirs_of(root):
    out = set()
    for base, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".ck"]
        out |= {os.path.relpath(os.path.join(base, d), root) for d in dirs}
    return out


def parents(files):
    out = set()
    for path in files:
        parts = path.split("/")[:-1]
        out |= {"/".join(parts[:i + 1]) for i in range(len(parts))}
    return out


def leftovers(root):
    meta = os.path.join(root, ".ck")
    return set(os.listdir(meta)) - {"history"} if os.path.isdir(meta) else set()


def apply_crashing(root, changeset, n):
    """Apply with a crash at the n-th disk change; False if it never fired."""
    fs = FileSystem(root, fault=crash_at(n))
    try:
        Applier(fs).apply(changeset)
    except Exception:
        if not fs._dead:
            raise
        return True
    return False


SCENARIOS = {
    "mixed": (
        {"a.txt": "alpha\n", "log.txt": "one\n", "old/gone.txt": "bye\n"},
        [Write("a.txt", "ALPHA ALPHA\n"), Append("log.txt", "two\n"),
         Delete("old/gone.txt"), Write("new/deep/file.txt", "fresh\n")],
        {"a.txt": "ALPHA ALPHA\n", "log.txt": "one\ntwo\n",
         "new/deep/file.txt": "fresh\n"},
    ),
    "chain": (
        {"a": "AAAA", "b": "BBBB"},
        [Rename("b", "c"), Rename("a", "b"), Append("b", "+")],
        {"b": "AAAA+", "c": "BBBB"},
    ),
    "swap": (
        {"left": "LLLL", "right": "RRRR"},
        [Rename("left", "tmp"), Rename("right", "left"), Rename("tmp", "right")],
        {"left": "RRRR", "right": "LLLL"},
    ),
    "file-to-dir": (
        {"conf": "old config"},
        [Rename("conf", "saved"), Write("conf/main", "new config")],
        {"saved": "old config", "conf/main": "new config"},
    ),
    "dir-to-file": (
        {"pkg/one": "1111"},
        [Rename("pkg/one", "tmp"), Rename("tmp", "pkg")],
        {"pkg": "1111"},
    ),
}


@pytest.mark.parametrize("name", SCENARIOS)
def test_plain_apply(tmp_path, name):
    before, ops, after = SCENARIOS[name]
    root = setup(tmp_path / "w", before)
    assert Applier(FileSystem(root)).apply(ChangeSet(name, ops)) == "applied"
    assert files_of(root) == after
    assert dirs_of(root) == parents(after)
    assert History(FileSystem(root)).applied() == [name]
    assert leftovers(root) == set()


@pytest.mark.parametrize("name", SCENARIOS)
def test_crash_at_every_point(tmp_path, name):
    before, ops, after = SCENARIOS[name]
    changeset = ChangeSet(name, ops)
    for n in range(1, 500):
        root = setup(tmp_path / str(n), before)
        if not apply_crashing(root, changeset, n):
            break
        left = files_of(root)
        done = History(FileSystem(root)).applied()
        assert done == [] or (done == [name] and left == after), n
        result = Applier(FileSystem(root)).recover()
        got = files_of(root)
        assert got in (before, after), n
        if left != before:
            assert got == after, n
        if got == after:
            assert dirs_of(root) == parents(after), n
            assert History(FileSystem(root)).applied() == [name], n
        else:
            assert result is None, n
            assert History(FileSystem(root)).applied() == [], n
        assert leftovers(root) == set(), n
        assert Applier(FileSystem(root)).recover() is None, n


@pytest.mark.parametrize("name", SCENARIOS)
def test_crash_during_recover(tmp_path, name):
    before, ops, after = SCENARIOS[name]
    changeset = ChangeSet(name, ops)
    for n in range(1, 500):
        probe = setup(tmp_path / f"{n}-probe", before)
        if not apply_crashing(probe, changeset, n):
            break
        for m in range(1, 500):
            root = setup(tmp_path / f"{n}-{m}", before)
            apply_crashing(root, changeset, n)
            changed = files_of(root) != before
            fs = FileSystem(root, fault=crash_at(m))
            try:
                Applier(fs).recover()
            except Exception:
                assert fs._dead, (n, m)
            crashed = fs._dead
            changed = changed or files_of(root) != before
            Applier(FileSystem(root)).recover()
            got = files_of(root)
            assert got == after or (got == before and not changed), (n, m)
            done = History(FileSystem(root)).applied()
            assert done == ([name] if got == after else []), (n, m)
            assert leftovers(root) == set(), (n, m)
            if not crashed:
                break


BEFORE = {"one": "1111", "two": "2222", "three": "3333"}
AFTER = {"one": "new one", "two": "new two", "three": "new three"}
THREE = ChangeSet("t", [Write(k, v) for k, v in AFTER.items()])


def half_done(tmp_path):
    """A workspace interrupted with exactly one of three files changed."""
    for n in range(1, 500):
        root = setup(tmp_path / f"h{n}", BEFORE)
        assert apply_crashing(root, THREE, n), "never saw a half-done state"
        files = files_of(root)
        new = [k for k in BEFORE if files.get(k) == AFTER[k]]
        if len(new) == 1:
            todo = [k for k in BEFORE if files.get(k) == BEFORE[k]]
            return root, new[0], todo[0]


def put(root, path, text):
    FileSystem(root).write(path, text)


@pytest.mark.parametrize("which", ["pending", "already-done"])
def test_third_party_edit_is_not_overwritten(tmp_path, which):
    root, done, todo = half_done(tmp_path)
    target = todo if which == "pending" else done
    put(root, target, "hands off")
    snapshot = files_of(root)
    with pytest.raises(RecoveryConflict) as err:
        Applier(FileSystem(root)).recover()
    assert err.value.paths == [target]
    assert files_of(root) == snapshot
    assert History(FileSystem(root)).applied() == []


def test_recovers_once_conflict_is_resolved(tmp_path):
    root, _, todo = half_done(tmp_path)
    put(root, todo, "hands off")
    with pytest.raises(RecoveryConflict):
        Applier(FileSystem(root)).recover()
    put(root, todo, BEFORE[todo])
    assert Applier(FileSystem(root)).recover() == "t"
    assert files_of(root) == AFTER


def test_apply_finishes_pending_first(tmp_path):
    root, _, _ = half_done(tmp_path)
    second = ChangeSet("u", [Append("one", "!")])
    assert Applier(FileSystem(root)).apply(second) == "applied"
    assert files_of(root) == {**AFTER, "one": "new one!"}
    assert History(FileSystem(root)).applied() == ["t", "u"]


def test_apply_stops_on_conflict_in_pending(tmp_path):
    root, _, todo = half_done(tmp_path)
    put(root, todo, "hands off")
    snapshot = files_of(root)
    with pytest.raises(RecoveryConflict):
        Applier(FileSystem(root)).apply(ChangeSet("u", [Write("x", "x")]))
    assert files_of(root) == snapshot


def test_apply_same_pending_id_is_skipped(tmp_path):
    root, _, _ = half_done(tmp_path)
    assert Applier(FileSystem(root)).apply(THREE) == "skipped"
    assert files_of(root) == AFTER
    assert History(FileSystem(root)).applied() == ["t"]


def test_recorded_change_set_is_never_rechecked(tmp_path):
    before, ops, after = SCENARIOS["mixed"]
    changeset = ChangeSet("m", ops)
    for n in range(1, 500):
        root = setup(tmp_path / str(n), before)
        if not apply_crashing(root, changeset, n):
            break
        if History(FileSystem(root)).applied() != ["m"]:
            continue
        put(root, "a.txt", "later edit")
        Applier(FileSystem(root)).recover()
        assert files_of(root)["a.txt"] == "later edit", n
        assert Applier(FileSystem(root)).apply(changeset) == "skipped"
        assert files_of(root) == {**after, "a.txt": "later edit"}, n


def test_reapply_is_skipped_even_if_preconditions_fail(tmp_path):
    root = setup(tmp_path / "w", {"a": "a"})
    changeset = ChangeSet("1", [Delete("a", expect="a")])
    Applier(FileSystem(root)).apply(changeset)
    put(root, "a", "back again")
    assert Applier(FileSystem(root)).apply(changeset) == "skipped"
    assert files_of(root) == {"a": "back again"}


@pytest.mark.parametrize("ops", [
    [Write("a", "x"), Delete("missing")],
    [Write("new", "x"), Write("new", "y", expect=None)],
    [Delete("a"), Append("a", "x")],
    [Write("d/e", "x"), Write("d", "y")],
    [Write("new", "x"), Write("a/b", "y")],
    [Rename("a", "b")],
    [Write("x", "x"), Rename("a", "x")],
])
def test_invalid_change_set_leaves_workspace_untouched(tmp_path, ops):
    root = setup(tmp_path / "w", {"a": "a", "b": "b"})
    with pytest.raises(PreconditionFailed):
        Applier(FileSystem(root)).apply(ChangeSet("bad", ops))
    assert files_of(root) == {"a": "a", "b": "b"}
    assert dirs_of(root) == set()
    assert History(FileSystem(root)).applied() == []
    assert Applier(FileSystem(root)).recover() is None


def test_preconditions_see_earlier_operations(tmp_path):
    root = setup(tmp_path / "w", {"a": "a"})
    ops = [Write("n", "1", expect=None), Append("n", "2"),
           Write("n", "3", expect="12"), Rename("a", "z"),
           Write("a", "again", expect=None), Delete("z", expect="a")]
    assert Applier(FileSystem(root)).apply(ChangeSet("ok", ops)) == "applied"
    assert files_of(root) == {"n": "3", "a": "again"}
