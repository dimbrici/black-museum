import ast
from pathlib import Path

import pytest
from sandbox import SolutionError, call

SOURCE = Path("/app/status.py")


def _label(code):
    return call("status", "http_label", code)


def _tree():
    return ast.parse(SOURCE.read_text())


def _function(tree, name):
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"no module-level function {name}")


def test_success_and_redirect_codes_have_own_labels():
    assert _label(200) == "OK"
    assert _label(201) == "Created"
    assert _label(204) == "No Content"
    assert _label(301) == "Redirect"
    assert _label(302) == "Redirect"


def test_client_codes_with_own_labels_beat_their_range():
    assert _label(404) == "Not Found"
    assert _label(418) == "Teapot"
    assert _label(429) == "Slow Down"


def test_other_2xx_is_success():
    assert _label(202) == "Success"
    assert _label(250) == "Success"
    assert _label(299) == "Success"


def test_other_3xx_is_redirection():
    assert _label(300) == "Redirection"
    assert _label(399) == "Redirection"


def test_other_4xx_is_client_error():
    assert _label(400) == "Client Error"
    assert _label(450) == "Client Error"


def test_5xx_is_server_error():
    assert _label(500) == "Server Error"
    assert _label(503) == "Server Error"


def test_1xx_is_info():
    assert _label(100) == "Info"
    assert _label(199) == "Info"


def test_codes_outside_1xx_to_5xx_raise():
    with pytest.raises(SolutionError, match="bad status: 600"):
        _label(600)
    with pytest.raises(SolutionError, match="bad status: 99"):
        _label(99)


def test_bool_is_rejected():
    with pytest.raises(SolutionError, match="ValueError"):
        _label(True)


def test_numeric_strings_are_accepted():
    assert _label("404") == "Not Found"
    assert _label(" 404 ") == "Not Found"


def test_http_label_has_few_branches():
    fn = _function(_tree(), "http_label")
    branches = [n for n in ast.walk(fn) if isinstance(n, (ast.If, ast.IfExp))]
    assert len(branches) <= 4, f"http_label has {len(branches)} if/else branches"


def test_module_defines_a_lookup_table():
    assert any(isinstance(n, ast.Dict) and len(n.keys) >= 6 for n in ast.walk(_tree()))


def test_signature_unchanged():
    args = _function(_tree(), "http_label").args
    assert [a.arg for a in args.args] == ["code"]
    assert not args.defaults and not args.kwonlyargs
    assert args.vararg is None and args.kwarg is None
