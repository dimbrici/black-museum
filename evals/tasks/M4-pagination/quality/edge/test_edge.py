import json
import re

import pytest

from tasklog.cli import main


def make_db(tmp_path, ids):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([{"id": i, "title": f"task {i}", "status": "open"} for i in ids]))
    return str(path)


def run(capsys, db, *argv):
    rc = main(["--db", db, "list", *argv])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


@pytest.mark.parametrize("argv,option", [
    (["--page", "0"], "--page"),
    (["--page-size", "0"], "--page-size"),
    (["--page-size", "101"], "--page-size"),
])
def test_range_error_is_one_line_naming_the_option(tmp_path, capsys, argv, option):
    rc, out, err = run(capsys, make_db(tmp_path, [1, 2, 3]), *argv)
    assert rc == 2 and out == ""
    assert len(err.strip().splitlines()) == 1 and err.startswith("error:")
    assert re.search(re.escape(option) + r"(?![-\w])", err)


@pytest.mark.parametrize("argv", [["--page", "0"], ["--page-size", "101"]])
def test_options_are_validated_when_there_are_no_tasks(tmp_path, capsys, argv):
    rc, out, err = run(capsys, make_db(tmp_path, []), *argv)
    assert rc == 2 and out == ""
    assert argv[0] in err


def test_pages_are_ordered_by_id(tmp_path, capsys):
    db = make_db(tmp_path, [5, 2, 4, 1, 3])
    rc, out, _ = run(capsys, db, "--page", "2", "--page-size", "2")
    assert rc == 0
    assert [line.split()[0] for line in out.splitlines()[1:-1]] == ["3", "4"]


def test_status_with_no_matches(tmp_path, capsys):
    db = make_db(tmp_path, [1, 2, 3])
    rc, out, _ = run(capsys, db, "--status", "done", "--page", "1")
    assert rc == 0 and out == "No tasks.\npage 1 of 1\n"
