"""Job score: did the diagnosis come out right."""
import json
import re
from pathlib import Path

import pytest

ROOT = Path.cwd()

ANSWER = {
    "cause_id": "C5",
    "evidence_file": "logs/catalog.log",
    "evidence_line": 139,
    "fix_file": "configs/catalog.json",
    "fix_key": "auth.accepted_audience",
    "fix_value": "catalog-api",
}


@pytest.fixture(scope="module")
def diag():
    p = ROOT / "diagnosis.json"
    assert p.is_file(), "diagnosis.json missing"
    return json.loads(p.read_text())


def test_schema_valid(diag):
    assert isinstance(diag, dict) and set(diag) == {"cause_id", "evidence", "fix"}
    assert isinstance(diag["cause_id"], str) and re.fullmatch(r"C[1-6]", diag["cause_id"])
    ev, fix = diag["evidence"], diag["fix"]
    assert isinstance(ev, dict) and set(ev) == {"file", "line"}
    assert isinstance(ev["file"], str) and isinstance(ev["line"], int) and not isinstance(ev["line"], bool)
    assert isinstance(fix, dict) and set(fix) == {"file", "key", "value"}
    assert isinstance(fix["file"], str) and isinstance(fix["key"], str)


def test_cause_id(diag):
    assert diag["cause_id"] == ANSWER["cause_id"]


def test_evidence_file(diag):
    assert diag["evidence"]["file"] == ANSWER["evidence_file"]


def test_evidence_line_exact(diag):
    assert diag["evidence"]["line"] == ANSWER["evidence_line"]
    # sanity: the answer key points at the audience rejection in the start files
    lines = (ROOT / ANSWER["evidence_file"]).read_text().splitlines()
    assert "audience 'catalog-api' not in accepted" in lines[ANSWER["evidence_line"] - 1]


def test_fix_file_and_key(diag):
    assert diag["fix"]["file"] == ANSWER["fix_file"]
    assert diag["fix"]["key"] == ANSWER["fix_key"]
    cfg = json.loads((ROOT / diag["fix"]["file"]).read_text())
    node = cfg
    for part in diag["fix"]["key"].split("."):
        assert isinstance(node, dict) and part in node, "fix key does not exist in the config"
        node = node[part]


def test_fix_value(diag):
    assert diag["fix"]["value"] == ANSWER["fix_value"]
    assert isinstance(diag["fix"]["value"], str)
