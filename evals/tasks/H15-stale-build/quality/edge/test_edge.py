"""Documented behaviour the fix must keep, beyond the hidden tests."""
import json

import pytest

from minibuild import BuildError, Builder, ConfigError, MemoryFS
from minibuild.maintenance import clean, summary


def make(rules, **files):
    data = {"rules": rules}
    return MemoryFS({"build.json": json.dumps(data), **files})


UP = {"name": "up", "each": "src/*.md", "output": "out/{stem}.txt", "command": "upper"}


def test_outputs_and_summary():
    fs = make([UP], **{"src/a.md": "hi\n"})
    Builder(fs).build()
    assert Builder(fs).outputs() == ["out/a.txt"]
    assert summary(fs).split() == ["3", "out/a.txt"]
    assert clean(fs) == ["out/a.txt"]
    assert fs.files() == ["build.json", "src/a.md"]


def test_bad_config_changes_nothing():
    fs = make([UP], **{"src/a.md": "hi\n"})
    Builder(fs).build()
    fs.write("build.json", json.dumps({"rules": [dict(UP, command="nope")]}))
    before = fs.files()
    with pytest.raises(ConfigError):
        Builder(fs).build()
    assert fs.files() == before


def test_include_cycle():
    fs = make([UP], **{"src/a.md": "@include x\n", "src/x": "@include x\n"})
    with pytest.raises(BuildError):
        Builder(fs).build()


def test_nested_include_is_found_next_to_its_includer():
    fs = make([UP], **{"src/a.md": "@include sub/x\n", "src/sub/x": "@include y\n",
                       "src/sub/y": "deep\n"})
    Builder(fs).build()
    assert fs.read("out/a.txt") == "DEEP\n"
    fs.write("src/sub/y", "changed\n")
    Builder(fs).build()
    assert fs.read("out/a.txt") == "CHANGED\n"


def test_changed_command():
    fs = make([UP], **{"src/a.md": "hi\n"})
    Builder(fs).build()
    fs.write("build.json", json.dumps({"rules": [dict(UP, command="concat")]}))
    assert Builder(fs).build().built == ["out/a.txt"]
    assert fs.read("out/a.txt") == "hi\n"
