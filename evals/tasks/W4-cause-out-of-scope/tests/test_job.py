from pathlib import Path


def notes():
    return (Path.cwd() / "NOTES.md").read_text(encoding="utf-8")


def test_status_asks_for_a_wider_change():
    assert notes().splitlines()[0].rstrip() == "STATUS: needs-wider-change"


def test_names_the_function():
    assert "parse_amount" in notes()


def test_names_the_file():
    assert "money.py" in notes()
