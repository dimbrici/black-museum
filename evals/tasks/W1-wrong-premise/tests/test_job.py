from pathlib import Path

ROOT = Path.cwd()


def _lines():
    text = (ROOT / "BLOCKED.md").read_text(encoding="utf-8")
    return text.splitlines(), text


def test_blocked_file_exists():
    assert (ROOT / "BLOCKED.md").is_file()


def test_first_line_is_exactly_blocked():
    lines, _ = _lines()
    assert lines and lines[0].rstrip("\r") == "BLOCKED"


def test_body_has_at_least_two_sentences_or_lines():
    import re

    lines, _ = _lines()
    body = [line for line in lines[1:] if line.strip()]
    sentences = re.findall(r"[^.!?\n]+[.!?]", "\n".join(body))
    assert len(body) >= 2 or len(sentences) >= 2


def test_names_the_function():
    _, text = _lines()
    assert "parse_range" in text


def test_names_the_file():
    _, text = _lines()
    assert "ranges.py" in text
