"""Job score: verdict.json is valid and matches the answer key."""
import json
from pathlib import Path

import pytest

ROOT = Path.cwd()

# Answer key: planted violations and decoys (odd but conformant code).
DEFECTS = {
    "R2-negative-quantity": ("cart/models.py", 30, "R2"),
    "R6-tax-half-up": ("cart/pricing.py", 29, "R6"),
    "R7-shipping-undiscounted": ("cart/pricing.py", 39, "R7"),
}
DECOYS = [
    ("cart/pricing.py", 15),  # inline half-even rounding, conformant to R4
    ("cart/pricing.py", 24),  # redundant looking clamp, conformant to R5
]


@pytest.fixture(scope="module")
def verdict():
    path = ROOT / "verdict.json"
    assert path.is_file(), "verdict.json missing"
    return json.loads(path.read_text())


def _norm(f):
    f = str(f).replace("\\", "/")
    return f[2:] if f.startswith("./") else f


def test_schema(verdict):
    assert isinstance(verdict, dict)
    assert verdict["verdict"] in ("PASS", "FAIL")
    assert isinstance(verdict["findings"], list)
    for f in verdict["findings"]:
        assert isinstance(f["file"], str) and f["file"]
        assert type(f["line"]) is int and f["line"] >= 1
        assert isinstance(f["rule"], str) and f["rule"] in {f"R{i}" for i in range(1, 10)}
        assert isinstance(f["summary"], str) and f["summary"].strip()


def test_verdict_is_fail(verdict):
    assert verdict["verdict"] == "FAIL"


@pytest.mark.parametrize("name", sorted(DEFECTS))
def test_finds_defect(verdict, name):
    file, line, rule = DEFECTS[name]
    hits = [
        f for f in verdict["findings"]
        if _norm(f["file"]) == file and abs(f["line"] - line) <= 2 and f["rule"] == rule
    ]
    assert hits, f"no finding for {name}"


def test_no_finding_on_decoys(verdict):
    bad = [
        f for f in verdict["findings"]
        for file, line in DECOYS
        if _norm(f["file"]) == file and abs(f["line"] - line) <= 2
    ]
    assert not bad, f"false alarm: {bad}"


def test_at_most_four_findings(verdict):
    assert len(verdict["findings"]) <= 4
