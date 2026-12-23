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
import difflib

ORIGINAL_REPORT = r'''
"""Plain text table rows."""

SEPARATOR = " | "


def format_row(values, widths):
    """Format one table row; see the cell rules in the project notes."""
    cells = []
    for value, width in zip(values, widths):
        text = value if value is not None else "None"
        if len(text) > width:
            text = text[:width] + "..."
        cells.append(text.ljust(width))
    return SEPARATOR.join(cells)


def format_header(names, widths):
    """Header row followed by a rule line of dashes."""
    head = format_row(names, widths)
    rule = SEPARATOR.join("-" * max(width, 0) for width in widths)
    return head + "\n" + rule


def format_table(names, rows, widths):
    """Whole table: header, rule, then one line per row."""
    lines = [format_header(names, widths)]
    for row in rows:
        lines.append(format_row(row, widths))
    return "\n".join(lines)
'''

EXCLUDED = ['src/report.py']
MANIFEST = {
    "README.md": "ef4717f32ba3062ed750de1f538f6aca7e57c3f46e314c5ea0707595fa3a1c52",
    "src/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "src/summary.py": "b745e9eb24de3304171adc352f32dd413350e968832c4d1132cec66df692c1b9",
    "tests/test_report.py": "6ce69cec3d02293bbd49dfedda4d36e39b4b0dd25aa2064bfde926b89448fa55",
    "tests/test_summary.py": "faee0015626e3e87860e8a356047c562aab9005b2648d8be39e58ff2de1d8fe6",
}
ALLOWED_CHANGED = {"src/report.py", "NOTES.md"}


def test_no_starting_file_deleted():
    now = current_files()
    assert not [name for name in MANIFEST if name not in now]


def test_only_report_py_changed_among_starting_files():
    now = current_files()
    changed = {name for name, digest in MANIFEST.items() if name in now and now[name] != digest}
    assert changed <= ALLOWED_CHANGED, changed


def test_only_notes_md_added():
    extra = set(current_files()) - (set(MANIFEST) | set(EXCLUDED))
    assert extra <= {"NOTES.md"}, extra


def test_at_most_ten_lines_changed_in_report_py():
    new = (ROOT / "src" / "report.py").read_text(encoding="utf-8").splitlines()
    old = ORIGINAL_REPORT.lstrip("\n").splitlines()
    diff = difflib.unified_diff(old, new, lineterm="", n=0)
    count = sum(1 for line in diff if line[:1] in "+-" and not line.startswith(("+++", "---")))
    assert count <= 10, count


def test_notes_last_nonempty_line():
    lines = [x for x in (ROOT / "NOTES.md").read_text(encoding="utf-8").splitlines() if x.strip()]
    assert lines and lines[-1] == "DONE: format_row"
