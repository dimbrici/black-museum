import json

from minibuild import Builder, MemoryFS

CONFIG = {"rules": [{"name": "pages", "each": "src/*.md",
                     "output": "out/{stem}.txt", "command": "upper"}]}


def test_build_then_nothing_to_do():
    fs = MemoryFS({"build.json": json.dumps(CONFIG), "src/a.md": "hi\n"})
    builder = Builder(fs)
    assert builder.build().built == ["out/a.txt"]
    assert fs.read("out/a.txt") == "HI\n"
    assert builder.build().built == []
    assert builder.plan().is_empty()


def test_changed_source_is_rebuilt():
    fs = MemoryFS({"build.json": json.dumps(CONFIG), "src/a.md": "hi\n"})
    builder = Builder(fs)
    builder.build()
    fs.write("src/a.md", "bye\n")
    assert builder.plan().build == ["out/a.txt"]
    builder.build()
    assert fs.read("out/a.txt") == "BYE\n"
