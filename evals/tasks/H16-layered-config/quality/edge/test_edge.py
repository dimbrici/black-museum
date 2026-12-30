import json

import pytest

from layercfg import File, Field, Loader, ParseError, ProfileError, Schema

SCHEMA = Schema({"a": Field(int, default=0), "items": Field(list, default=[]),
                 "labels": Field(dict, default={})})


def write(tmp_path, name, data):
    path = tmp_path / name
    path.write_text(json.dumps(data))
    return str(path)


def load(files, profile=None, **kw):
    return Loader(SCHEMA, files, env={}, profile=profile, **kw).load()


def test_grandparents_of_left_parent_come_first(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {
        "g": {"items+": ["g"]}, "l": {"extends": "g", "items+": ["l"]},
        "r": {"items+": ["r"]}, "c": {"extends": ["l", "r"], "items+": ["c"]}}})
    assert load([a], "c")["items"] == ["g", "l", "r", "c"]


def test_self_cycle(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"me": {"extends": "me"}}})
    with pytest.raises(ProfileError, match="me"):
        load([a], "me")


def test_missing_optional_file_with_profile(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"p": {"a": 1}}})
    files = [a, File(str(tmp_path / "none.json"), required=False)]
    assert load(files, "p")["a"] == 1


def test_no_profile_ignores_profiles_key(tmp_path):
    a = write(tmp_path, "a.json", {"a": 3, "profiles": {"p": {"a": 1}}})
    config = load([a])
    assert config["a"] == 3 and "profiles" not in config


def test_non_strict_still_drops_extends(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"b": {}, "p": {"extends": "b", "a": 1}}})
    assert "extends" not in load([a], "p", strict=False)


def test_extends_object_is_parse_error(tmp_path):
    a = write(tmp_path, "a.json", {"profiles": {"p": {"extends": {"x": 1}}}})
    with pytest.raises(ParseError):
        load([a])
