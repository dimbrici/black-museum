import ast
from pathlib import Path

from sandbox import call

SOURCE = Path("/app/pricing.py")


def _quote(*args):
    return call("pricing", "quote", *args)


def _tree():
    return ast.parse(SOURCE.read_text())


def _function(tree, name):
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"no module-level function {name}")


def _helpers(tree):
    return {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name != "quote"}


def _called_names(fn):
    return {n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


def test_tier_name_is_case_insensitive():
    assert _quote([["100.00", 1]], "GOLD", None) == "90.00"
    assert _quote([["100.00", 1]], "Silver", None) == "95.00"


def test_unknown_tier_gets_no_discount():
    assert _quote([["100.00", 1]], "bronze", None) == "100.00"


def test_coupon_is_taken_after_tier_discount():
    assert _quote([["100.00", 1]], "gold", "SAVE5") == "85.00"


def test_free_shipping_starts_at_exactly_50():
    assert _quote([["50.00", 1]], "", None) == "50.00"
    assert _quote([["49.99", 1]], "", None) == "54.98"


def test_free_shipping_is_judged_before_discounts():
    assert _quote([["52.00", 1]], "gold", None) == "46.80"


def test_total_is_floored_at_zero_before_shipping():
    assert _quote([["3.00", 1]], "", "SAVE5") == "4.99"


def test_rounding_happens_only_at_the_end():
    assert _quote([["10.05", 1]], "gold", None) == "14.04"


def test_rounding_is_half_up():
    assert _quote([["10.10", 1]], "silver", None) == "14.59"


def test_empty_order_is_zero_without_shipping():
    assert _quote([], "gold", None) == "0.00"


def test_quote_signature_unchanged():
    args = _function(_tree(), "quote").args
    assert [a.arg for a in args.args] == ["items", "tier", "coupon"]
    assert not args.defaults and not args.kwonlyargs
    assert args.vararg is None and args.kwarg is None


def test_quote_body_is_short():
    fn = _function(_tree(), "quote")
    statements = sum(isinstance(n, ast.stmt) for n in ast.walk(fn)) - 1
    assert statements <= 12, f"quote() has {statements} statements"


def test_quote_calls_helper_functions():
    tree = _tree()
    assert len(_called_names(_function(tree, "quote")) & _helpers(tree)) >= 3
