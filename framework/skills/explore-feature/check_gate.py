#!/usr/bin/env python3
"""Entry gate for the explore-feature skill.

Usage:
    check_gate.py <brief.md>

Rules:
  * The claim ledger is the first Markdown table (outside fenced code blocks)
    whose header has the columns ID, Route and Affects choice (case-insensitive,
    surrounding backticks and asterisks ignored). Other columns are ignored.
  * Affects choice must be yes or no. A row blocks when it is yes and its
    Route (backticks stripped) starts with "unverified", case-insensitive.
  * If any row blocks, no direction may be recommended.
  * A "Gate check:" line in the brief must agree with the computed result, and
    a "Recommended direction:" line must start with "Withheld" while blocked.

Output: "gate: PASS" or "gate: BLOCKED <ID>, ...", plus mismatch lines.
Exit codes: 0 PASS and consistent; 1 BLOCKED or mismatch; 2 usage or input error.
"""

import re
import sys


class GateError(Exception):
    pass


def split_row(line):
    line = line.strip()
    line = line.removeprefix("|")
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def norm(cell):
    return cell.strip().strip("`*").strip().lower()


def unfenced(lines):
    fenced = False
    for line in lines:
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            yield line


def is_separator(line):
    return "|" in line and re.fullmatch(r"[\s|:-]+", line) is not None and "-" in line


def find_ledger(lines):
    for i in range(len(lines) - 1):
        if "|" not in lines[i] or not is_separator(lines[i + 1]):
            continue
        cols = [norm(c) for c in split_row(lines[i])]
        if not {"id", "route", "affects choice"} <= set(cols):
            continue
        rows = []
        for line in lines[i + 2 :]:
            if "|" not in line:
                break
            rows.append(split_row(line))
        return cols, rows
    raise GateError("no claim ledger table (columns ID, Route, Affects choice) found")


def blocking_ids(cols, rows):
    i_id, i_route, i_aff = (cols.index(n) for n in ("id", "route", "affects choice"))
    blocked = []
    for row in rows:
        row = row + [""] * (len(cols) - len(row))
        rid = row[i_id].strip("`* ")
        affects = norm(row[i_aff])
        if affects not in ("yes", "no"):
            raise GateError(f"row {rid}: Affects choice must be yes or no, got {row[i_aff]!r}")
        if affects == "yes" and norm(row[i_route]).startswith("unverified"):
            blocked.append(rid)
    return blocked


def after(lines, label):
    for line in lines:
        if label in line:
            return line.split(label, 1)[1].lstrip("*_ \t:").strip()
    return None


def check(text):
    lines = list(unfenced(text.splitlines()))
    cols, rows = find_ledger(lines)
    blocked = blocking_ids(cols, rows)
    result = "BLOCKED" if blocked else "PASS"
    out = ["gate: " + (f"BLOCKED {', '.join(blocked)}" if blocked else "PASS")]
    ok = not blocked
    gate = after(lines, "Gate check:")
    if gate is not None:
        m = re.search(r"\b(PASS|BLOCKED)\b", gate)
        if m and m.group(1) != result:
            out.append(f"mismatch: brief says {m.group(1)}, the ledger says {result}")
            ok = False
    rec = after(lines, "Recommended direction:")
    if blocked and rec and not rec.lower().startswith("withheld"):
        out.append("mismatch: a direction is recommended while the gate is BLOCKED")
    return out, ok and len(out) == 1


def main(argv):
    if len(argv) != 1:
        print("check_gate: usage: check_gate.py <brief.md>", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as f:
            text = f.read()
        out, ok = check(text)
    except (OSError, UnicodeDecodeError, GateError) as e:
        print(f"check_gate: {e}", file=sys.stderr)
        return 2
    print("\n".join(out))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
