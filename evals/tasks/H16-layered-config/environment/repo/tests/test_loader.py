import json

from layercfg import Field, Loader, Schema

SCHEMA = Schema({
    "db.host": Field(str, default="localhost"),
    "db.port": Field(int, default=5432),
    "plugins": Field(list, default=["core"]),
})


def write(path, data):
    path.write_text(json.dumps(data))
    return str(path)


def test_later_file_wins_and_env_beats_files(tmp_path):
    a = write(tmp_path / "a.json", {"db": {"host": "a", "port": 1}})
    b = write(tmp_path / "b.json", {"db": {"host": "b"}})
    config = Loader(SCHEMA, [a, b], env={"APP_DB__PORT": "7"}).load()
    assert config["db.host"] == "b"
    assert config["db.port"] == 7
    assert config.source("db.port") == "env:APP_DB__PORT"


def test_append_and_unset(tmp_path):
    a = write(tmp_path / "a.json", {"plugins+": ["x"], "db": {"port": 9}})
    b = write(tmp_path / "b.json", {"db": {"port": None}})
    config = Loader(SCHEMA, [a, b], env={}).load()
    assert config["plugins"] == ["core", "x"]
    assert config["db.port"] == 5432
