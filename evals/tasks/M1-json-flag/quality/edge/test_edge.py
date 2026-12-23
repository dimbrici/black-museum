import json

from inventory.cli import main


def test_item_value_is_rounded(tmp_path, capsys):
    db = str(tmp_path / "s.json")
    assert main(["--db", db, "add", "A", "Widget", "3", "0.1"]) == 0
    capsys.readouterr()
    assert main(["--db", db, "show", "A", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["value"] == 0.3
