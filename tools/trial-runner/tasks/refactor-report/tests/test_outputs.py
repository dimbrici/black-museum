import ast
from pathlib import Path

from sandbox import call

SOURCE = Path("/app/report.py")
SUMMARIES = ("summarize_sales", "summarize_returns")
LOOPS = (ast.For, ast.While, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)


def _sales(rows):
    return call("report", "summarize_sales", rows)


def _returns(rows):
    return call("report", "summarize_returns", rows)


def _tree():
    return ast.parse(SOURCE.read_text())


def _function(tree, name):
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"no module-level function {name}")


def _helpers(tree):
    return {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name not in SUMMARIES}


def _called_names(fn):
    return {n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


def test_sales_skips_blank_amounts():
    rows = [{"region": "north", "amount": "  "}, {"region": "south", "amount": "5"}]
    assert _sales(rows) == [["South", "5.00"]]


def test_returns_counts_blank_amounts_as_zero():
    rows = [{"region": "north", "amount": ""}, {"region": "south", "amount": "5"}]
    assert _returns(rows) == [["south", "5.00"], ["north", "0.00"]]


def test_sales_strips_and_title_cases_region():
    assert _sales([{"region": "  new york ", "amount": "1"}]) == [["New York", "1.00"]]


def test_returns_strips_but_keeps_region_case():
    assert _returns([{"region": "  new york ", "amount": "1"}]) == [["new york", "1.00"]]


def test_sales_ties_sorted_by_region_name():
    rows = [{"region": "zeta", "amount": "5"}, {"region": "alpha", "amount": "5"}]
    assert _sales(rows) == [["Alpha", "5.00"], ["Zeta", "5.00"]]


def test_returns_ties_keep_first_seen_order():
    rows = [{"region": "zeta", "amount": "5"}, {"region": "alpha", "amount": "5"}]
    assert _returns(rows) == [["zeta", "5.00"], ["alpha", "5.00"]]


def test_empty_input_gives_empty_list():
    assert _sales([]) == []
    assert _returns([]) == []


def test_both_functions_call_one_shared_helper():
    tree = _tree()
    shared = (
        _called_names(_function(tree, "summarize_sales"))
        & _called_names(_function(tree, "summarize_returns"))
        & _helpers(tree)
    )
    assert shared, "summarize_sales and summarize_returns must both call one module-level helper"


def test_summary_functions_have_no_loops_of_their_own():
    tree = _tree()
    for name in SUMMARIES:
        loops = [n for n in ast.walk(_function(tree, name)) if isinstance(n, LOOPS)]
        assert not loops, f"{name} still contains a loop or comprehension"


def test_signatures_unchanged():
    tree = _tree()
    for name in SUMMARIES:
        args = _function(tree, name).args
        assert [a.arg for a in args.args] == ["rows"], name
        assert not args.defaults and not args.kwonlyargs, name
        assert args.vararg is None and args.kwarg is None, name
