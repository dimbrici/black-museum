"""Job score: the merged package behaves as the instruction says."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))

import inventory  # noqa: E402
from inventory import pricing, report, restock  # noqa: E402


def test_bulk_discount_a():
    assert pricing.compute_total([(300, 10)]) == 2700
    assert pricing.compute_total([(300, 9)]) == 2700
    assert pricing.compute_total([(300, 25), (1000, 2)]) == 6750 + 2000


def test_bulk_discount_rounds_down():
    # 2255 // 10 == 225, so 2255 - 225
    assert pricing.compute_total([(205, 11)]) == 2030
    assert pricing.compute_total([(1001, 10)]) == 10010 - 1001


def test_handling_fee_b():
    assert pricing.compute_total([(100, 5)]) == 750
    assert pricing.compute_total([(1999, 1)]) == 2249
    assert pricing.compute_total([(2000, 1)]) == 2000
    assert pricing.compute_total([]) == 0


def test_non_positive_quantities_ignored():
    assert pricing.compute_total([(100, -3), (100, 5)]) == 750
    assert pricing.compute_total([(100, -1)]) == 0
    assert pricing.compute_total([(100, 0)]) == 0


def test_both_fee_looks_at_discounted_sum():
    assert pricing.compute_total([(210, 10)]) == 2140
    assert pricing.compute_total([(210, 10), (50, 1)]) == 2190
    assert pricing.compute_total([(200, 10), (100, 0)]) == 2050
    assert pricing.compute_total([(300, 10), (100, -5)]) == 2700


def test_report_uses_combined_pricing():
    order = {"lines": [{"price": 210, "qty": 10}]}
    assert report.order_total(order) == 2140
    assert report.summary([order, {"lines": [{"price": 2500, "qty": 1}]}]) == {
        "count": 2,
        "revenue": 2140 + 2500,
    }


def test_restock_cost_new_caller():
    assert restock.restock_cost([(210, 10)]) == 2140
    assert restock.restock_cost([(100, 5)]) == 750
    assert inventory.restock_cost([(100, -1)]) == 0


def test_exports_renamed():
    assert inventory.compute_total is pricing.compute_total
    assert not hasattr(inventory, "compute")
    assert not hasattr(pricing, "compute")
    assert not hasattr(restock, "compute")


def test_no_leftover_compute_name():
    files = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    pattern = re.compile(r"\bcompute\b")
    left = []
    for f in files:
        p = ROOT / f
        if p.is_file() and p.suffix in {".py", ".md", ".toml", ".txt"}:
            if pattern.search(p.read_text()):
                left.append(f)
    assert not left, f"old name still used in: {left}"


def test_visible_tests_pass():
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout[-800:]
    assert "passed" in r.stdout


def test_visible_tests_include_both_branches():
    # the merged test suite must still hold the tests of both branches
    text = "".join(p.read_text() for p in (ROOT / "tests").glob("test_*.py"))
    assert "restock_cost" in text
    assert re.search(r"\b2030\b", text) or re.search(r"\b2700\b", text)
