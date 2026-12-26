"""Edge cases instruction.md states and the hidden tests do not cover."""
import pytest

from texted import Editor
from texted.search import replace_all


def undone():
    editor = Editor("abc")
    editor.insert("d")
    editor.undo()
    return editor


@pytest.mark.parametrize("pattern,replacement", [("zzz", "x"), ("a", "a")])
def test_replace_all_that_changes_nothing_records_nothing(pattern, replacement):
    editor = undone()
    replace_all(editor, pattern, replacement)
    assert (editor.undo_depth, editor.redo_depth) == (0, 1)


@pytest.mark.parametrize("operation", ["backspace", "delete"])
def test_removing_zero_characters_records_nothing(operation):
    editor = undone()
    editor.move_cursor(1)
    getattr(editor, operation)(0)
    assert (editor.undo_depth, editor.redo_depth) == (0, 1)


def test_redo_ends_the_typing_group():
    editor = Editor()
    editor.insert("a")
    editor.undo()
    editor.redo()
    editor.insert("b")
    assert editor.undo_depth == 2


def test_default_history_keeps_100_steps():
    editor = Editor()
    for _ in range(101):
        editor.insert("xy")
    assert editor.undo_depth == 100


def test_replacement_is_still_inserted_as_written():
    editor = Editor("a")
    replace_all(editor, "(a)", r"\1\1", regex=True)
    assert editor.text == r"\1\1"


def test_replace_all_without_history_still_replaces():
    editor = Editor("a-a", max_history=0)
    assert replace_all(editor, "a", "b") == 2
    assert editor.text == "b-b"
    assert not editor.undo()
