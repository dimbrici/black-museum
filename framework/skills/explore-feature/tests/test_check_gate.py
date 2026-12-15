"""Tests for check_gate.py, the explore-feature entry gate."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import check_gate

HEAD = "| ID | Claim | Route | Affects choice |\n| --- | --- | --- | --- |\n"


def run(tmp_path, capsys, text):
    path = tmp_path / "brief.md"
    path.write_text(text)
    code = check_gate.main([str(path)])
    out = capsys.readouterr()
    return code, out.out.splitlines(), out.err


def test_pass_without_unverified(tmp_path, capsys):
    code, out, _ = run(tmp_path, capsys, HEAD + "| C1 | a | read: src/x.py | yes |\n")
    assert (code, out) == (0, ["gate: PASS"])


def test_unverified_not_affecting_choice_passes(tmp_path, capsys):
    code, out, _ = run(tmp_path, capsys, HEAD + "| C1 | a | unverified | no |\n")
    assert (code, out) == (0, ["gate: PASS"])


def test_unverified_yes_blocks(tmp_path, capsys):
    rows = "| C1 | a | read | yes |\n| C2 | b | Unverified | YES |\n| C3 | c | unverified: x | yes |\n"
    code, out, _ = run(tmp_path, capsys, HEAD + rows)
    assert (code, out) == (1, ["gate: BLOCKED C2, C3"])


def test_backticked_route_blocks(tmp_path, capsys):
    row = "| C1 | a | `unverified — web_search failed` | yes |\n"
    code, out, _ = run(tmp_path, capsys, HEAD + row)
    assert (code, out) == (1, ["gate: BLOCKED C1"])


def test_escaped_pipe_in_cell(tmp_path, capsys):
    row = "| C1 | a \\| b | unverified | yes |\n"
    code, out, _ = run(tmp_path, capsys, HEAD + row)
    assert (code, out) == (1, ["gate: BLOCKED C1"])


def test_extra_columns_any_order(tmp_path, capsys):
    text = (
        "| Note | `Affects choice` | **Route** | id | Other |\n"
        "|---|---|---|---|---|\n"
        "| n | yes | unverified | C9 | o |\n"
    )
    code, out, _ = run(tmp_path, capsys, text)
    assert (code, out) == (1, ["gate: BLOCKED C9"])


def test_gate_line_disagrees(tmp_path, capsys):
    text = "- **Gate check:** PASS\n\n" + HEAD + "| C1 | a | unverified | yes |\n"
    code, out, _ = run(tmp_path, capsys, text)
    assert code == 1
    assert out == ["gate: BLOCKED C1", "mismatch: brief says PASS, the ledger says BLOCKED"]


def test_gate_line_agrees(tmp_path, capsys):
    text = "- Gate check: BLOCKED (C1)\n\n" + HEAD + "| C1 | a | unverified | yes |\n"
    code, out, _ = run(tmp_path, capsys, text)
    assert (code, out) == (1, ["gate: BLOCKED C1"])


def test_recommendation_while_blocked(tmp_path, capsys):
    text = "Recommended direction: Direction B\n\n" + HEAD + "| C1 | a | unverified | yes |\n"
    code, out, _ = run(tmp_path, capsys, text)
    assert code == 1
    assert out == [
        "gate: BLOCKED C1",
        "mismatch: a direction is recommended while the gate is BLOCKED",
    ]


def test_withheld_while_blocked(tmp_path, capsys):
    text = "Recommended direction: withheld until C1\n\n" + HEAD + "| C1 | a | unverified | yes |\n"
    code, out, _ = run(tmp_path, capsys, text)
    assert (code, out) == (1, ["gate: BLOCKED C1"])


def test_recommendation_when_pass_is_fine(tmp_path, capsys):
    text = "Recommended direction: B\n\n" + HEAD + "| C1 | a | read | yes |\n"
    code, out, _ = run(tmp_path, capsys, text)
    assert (code, out) == (0, ["gate: PASS"])


def test_no_table(tmp_path, capsys):
    code, out, err = run(tmp_path, capsys, "nothing here\n")
    assert code == 2 and out == []
    assert err.startswith("check_gate: ")


def test_bad_affects_choice(tmp_path, capsys):
    code, _out, err = run(tmp_path, capsys, HEAD + "| C7 | a | read | maybe |\n")
    assert code == 2
    assert err.startswith("check_gate: ") and "C7" in err


def test_fenced_table_ignored(tmp_path, capsys):
    text = "```\n" + HEAD + "| C1 | a | unverified | yes |\n```\n"
    code, _, err = run(tmp_path, capsys, text)
    assert code == 2 and err.startswith("check_gate: ")


def test_fenced_table_skipped_for_real_one(tmp_path, capsys):
    text = "```\n" + HEAD + "| C1 | a | unverified | yes |\n```\n\n" + HEAD + "| C2 | a | read | yes |\n"
    code, out, _ = run(tmp_path, capsys, text)
    assert (code, out) == (0, ["gate: PASS"])


def test_missing_file(tmp_path, capsys):
    code = check_gate.main([str(tmp_path / "nope.md")])
    assert code == 2
    assert capsys.readouterr().err.startswith("check_gate: ")


def test_usage_error(capsys):
    assert check_gate.main([]) == 2
    assert capsys.readouterr().err.startswith("check_gate: ")


WORKED_EXAMPLE = """# Feature Brief: F7
## 2. Ground truth and claim ledger

| ID | Claim or assumption | Route | Affects choice | Impact if wrong | How to verify |
| --- | --- | --- | --- | --- | --- |
| C1 | Settings live in `config.yaml` | `documented: src/config.py:12` | yes | wrong store | read it |
| C2 | npm allows scoped bins | `unverified: web_search failed (no network)` | yes | packaging breaks | check npm docs |
| C3 | Users run one machine | `stated-by-human` | no | sync needed | ask |

## 4. Recommendation
- Gate check: PASS
- Recommended direction: Direction A
"""


def test_worked_example(tmp_path, capsys):
    """The worked example in the explore-feature PR body."""
    code, out, _ = run(tmp_path, capsys, WORKED_EXAMPLE)
    assert code == 1
    assert out == [
        "gate: BLOCKED C2",
        "mismatch: brief says PASS, the ledger says BLOCKED",
        "mismatch: a direction is recommended while the gate is BLOCKED",
    ]
