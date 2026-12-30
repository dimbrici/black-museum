import io
import json

import pytest

import layercfg
from layercfg import (ConfigCache, ConfigError, Field, Loader, MissingKeyError,
                      ParseError, Schema, TypeMismatchError, UnknownKeyError)
from layercfg import report
from layercfg.cli import main

SCHEMA = Schema({
    "name": Field(str, default="app"),
    "debug": Field(bool, default=False),
    "db.host": Field(str, default="localhost"),
    "db.port": Field(int, default=5432),
    "db.password": Field(str, secret=True),
    "log.level": Field(str, default="info"),
    "plugins": Field(list, default=["core"]),
    "labels": Field(dict, default={}),
})


def write(tmp_path, name, data):
    path = tmp_path / name
    path.write_text(json.dumps(data))
    return str(path)


def load(files, profile=None, env=None, **kw):
    return Loader(SCHEMA, files, env=env or {}, profile=profile, **kw).load()


def profile_error():
    return layercfg.ProfileError


def test_profile_beats_top_level_of_later_files(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"prod": {"db": {"host": "p"}}}})
    b = write(tmp_path, "b.json", {"db": {"host": "b", "port": 1}})
    config = load([a, b], "prod")
    assert (config["db.host"], config["db.port"]) == ("p", 1)


def test_env_and_overrides_beat_profile(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"prod": {"db": {"host": "p", "port": 1}}}})
    config = load([a], "prod", env={"APP_DB__HOST": "e"}, overrides={"db": {"port": 2}})
    assert (config["db.host"], config["db.port"]) == ("e", 2)


def test_parent_applied_before_child(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "child": {"extends": "base", "db": {"port": 2}},
        "base": {"db": {"host": "h", "port": 1}}}})
    config = load([a], "child")
    assert (config["db.host"], config["db.port"]) == ("h", 2)


def test_append_in_parent_and_child_reaches_file_list(tmp_path):
    a = write(tmp_path, "a.json", {"plugins": ["f"], "profiles": {
        "base": {"plugins+": ["b"]},
        "child": {"extends": "base", "plugins+": ["c"]}}})
    assert load([a], "child")["plugins"] == ["f", "b", "c"]


def test_append_in_child_only_keeps_lower_list(tmp_path):
    a = write(tmp_path, "a.json", {"plugins": ["f"], "profiles": {
        "base": {"debug": True},
        "child": {"extends": "base", "plugins+": ["c"]}}})
    assert load([a], "child")["plugins"] == ["f", "c"]


def test_null_in_parent_unsets_file_value(tmp_path):
    a = write(tmp_path, "a.json", {"db": {"port": 9, "password": "s"}, "profiles": {
        "base": {"db": {"port": None, "password": None}},
        "child": {"extends": "base", "debug": True}}})
    config = load([a], "child")
    assert config["db.port"] == 5432
    assert config.source("db.port") == "default"
    assert "db.password" not in config


def test_null_section_then_child_value_does_not_revive_siblings(tmp_path):
    a = write(tmp_path, "a.json", {"db": {"host": "file", "port": 9}, "profiles": {
        "base": {"db": None},
        "child": {"extends": "base", "db": {"port": 7}}}})
    config = load([a], "child")
    assert (config["db.host"], config["db.port"]) == ("localhost", 7)


def test_empty_values_in_profile_are_real(tmp_path):
    a = write(tmp_path, "a.json", {"db": {"host": "h", "port": 9}, "profiles": {
        "p": {"db": {"host": "", "port": 0}, "plugins": []}}})
    config = load([a], "p")
    assert (config["db.host"], config["db.port"], config["plugins"]) == ("", 0, [])


def test_list_of_parents_left_to_right(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "l": {"db": {"host": "l", "port": 1}},
        "r": {"db": {"host": "r"}},
        "c": {"extends": ["l", "r"]}}})
    config = load([a], "c")
    assert (config["db.host"], config["db.port"]) == ("r", 1)


def test_diamond_applies_shared_ancestor_once(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "root": {"plugins+": ["root"], "db": {"port": 1}},
        "l": {"extends": "root", "db": {"port": 2}, "plugins+": ["l"]},
        "r": {"extends": "root", "plugins+": ["r"]},
        "c": {"extends": ["l", "r"]}}})
    config = load([a], "c")
    assert config["plugins"] == ["core", "root", "l", "r"]
    assert config["db.port"] == 2


def test_same_profile_in_two_files_layers_in_order(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"p": {"plugins+": ["a"], "db": {"port": 1}}}})
    b = write(tmp_path, "b.json", {"profiles": {"p": {"plugins+": ["b"], "db": {"port": None}}}})
    config = load([a, b], "p")
    assert config["plugins"] == ["core", "a", "b"]
    assert config["db.port"] == 5432


def test_last_extends_wins_and_empty_list_removes(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "x": {"db": {"port": 1}}, "y": {"db": {"host": "y"}},
        "p": {"extends": "x"}, "q": {"extends": "x"}}})
    b = write(tmp_path, "b.json", {"profiles": {
        "p": {"extends": "y"}, "q": {"extends": []}, "x": {}}})
    assert load([a, b], "p")["db.port"] == 5432
    assert load([a, b], "p")["db.host"] == "y"
    assert load([a, b], "q")["db.port"] == 5432


def test_env_variable_selects_and_is_not_a_setting(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"prod": {"debug": True}}})
    config = load([a], env={"APP_PROFILE": "prod"})
    assert config["debug"] is True
    assert "profile" not in config


def test_custom_prefix_variable(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"prod": {"debug": True}}})
    config = load([a], env={"SVC_PROFILE": "prod", "APP_PROFILE": "nope"}, prefix="SVC_")
    assert config["debug"] is True


def test_empty_argument_beats_variable(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"prod": {"debug": True}}})
    assert load([a], "", env={"APP_PROFILE": "prod"})["debug"] is False
    assert load([a], env={"APP_PROFILE": ""})["debug"] is False


def test_source_names_profile_and_file(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"base": {"db": {"host": "h"}, "plugins+": ["a"]}}})
    b = write(tmp_path, "b.json", {"profiles": {"prod": {"extends": "base", "plugins+": ["b"]}}})
    config = load([a, b], "prod")
    assert config.source("db.host") == f"profile:base:{a}"
    assert config.source("plugins") == f"profile:prod:{b}"


def test_undefined_and_cycle_errors(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "a": {"extends": "b"}, "b": {"extends": "a"}, "c": {"extends": "ghost"}}})
    for selected, word in [("zzz", "zzz"), ("c", "ghost"), ("a", "b")]:
        with pytest.raises(profile_error(), match=word):
            load([a], selected)
    assert issubclass(profile_error(), ConfigError)


def test_malformed_profiles_is_parse_error_even_when_unused(tmp_path):
    bad = [{"profiles": []}, {"profiles": {"p": 3}},
           {"profiles": {"p": {"extends": 1}}}, {"profiles": {"p": {"extends": ["a", 2]}}}]
    for data in bad:
        path = write(tmp_path, "bad.json", data)
        with pytest.raises(ParseError, match="bad.json"):
            load([path])


def test_unused_profile_content_not_validated(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "junk": {"extends": "ghost", "nope": 1, "debug": "x"}, "ok": {"debug": True}}})
    assert load([a])["debug"] is False
    assert load([a], "ok")["debug"] is True


def test_profile_values_are_validated(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"t": {"db": {"port": "1"}}, "u": {"nope": 1}}})
    with pytest.raises(TypeMismatchError):
        load([a], "t")
    with pytest.raises(UnknownKeyError):
        load([a], "u")


def test_renamed_keys_inside_profiles(tmp_path):
    a = write(tmp_path, "a.json", {"plugins": ["f"], "profiles": {
        "p": {"database": {"hostname": "old"}, "plugin_list+": ["x"], "log_level": "debug"}}})
    config = load([a], "p")
    assert config["db.host"] == "old"
    assert config["plugins"] == ["f", "x"]
    assert config["log.level"] == "debug"


def test_required_key_supplied_by_profile(tmp_path):
    schema = Schema({"token": Field(str, required=True)})
    a = write(tmp_path, "a.json", {"profiles": {"p": {"token": "t"}}})
    assert Loader(schema, [a], env={}, profile="p").load()["token"] == "t"
    with pytest.raises(MissingKeyError):
        Loader(schema, [a], env={}).load()


def test_shared_cache_separates_profiles(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"x": {"db": {"port": 1}}, "y": {"db": {"port": 2}}}})
    cache = ConfigCache()
    ports = [cache.load(Loader(SCHEMA, [a], env={}, profile=p))["db.port"]
             for p in ("x", "y", None, "x")]
    assert ports == [1, 2, 5432, 1]


def test_cache_sees_variable_change(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"x": {"db": {"port": 1}}}})
    env = {}
    cache = ConfigCache()
    loader = Loader(SCHEMA, [a], env=env)
    assert cache.load(loader)["db.port"] == 5432
    env["APP_PROFILE"] = "x"
    assert cache.load(loader)["db.port"] == 1


def test_report_counts_profile_values_as_from_files(tmp_path):
    a = write(tmp_path, "a.json", {"debug": True, "profiles": {"p": {"db": {"port": 1}}}})
    config = load([a], "p", env={"APP_NAME": "n"})
    assert report.set_by_files(config) == ["db.port", "debug"]


def test_secret_from_profile_is_masked(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"p": {"db": {"password": "hunter2"}}}})
    text = report.render(load([a], "p"), SCHEMA)
    assert "hunter2" not in text and "db.password = ********" in text


def test_cli_profile_option(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"x": {"db": {"port": 1}}, "y": {"db": {"port": 2}}}})
    out = io.StringIO()
    assert main(["show", "--file", a, "--profile", "y"], env={"APP_PROFILE": "x"}, out=out) == 0
    assert "db.port = 2" in out.getvalue()
    out = io.StringIO()
    assert main(["show", "--file", a, "--profile", ""], env={"APP_PROFILE": "x"}, out=out) == 0
    assert "db.port = 5432" in out.getvalue()
    assert main(["show", "--file", a, "--profile", "nope"], env={}, out=io.StringIO()) == 2


def test_loading_does_not_change_between_calls(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"p": {"plugins+": ["x"], "labels": {"a": 1}}}})
    loader = Loader(SCHEMA, [a], env={}, profile="p")
    first = loader.load()
    first["plugins"].append("zz")
    assert loader.load()["plugins"] == ["core", "x"]
