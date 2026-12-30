import json

import pytest

from minibuild import BuildError, Builder, MemoryFS, SimulatedCrash
from minibuild.maintenance import clean
from minibuild.packager import package
from minibuild.watch import Watcher

PAGES = {"name": "pages", "each": "src/*.md", "output": "gen/{stem}.txt",
         "command": "page", "args": {"title": "${site}"}}
BUNDLE = {"name": "bundle", "all": ["gen/*.txt"], "output": "out/all.bundle",
          "command": "concat", "args": {"banner": True}}


def config(rules=(BUNDLE, PAGES), site="Docs", include_dirs=("inc", "vendor/inc")):
    return json.dumps({"vars": {"site": site}, "include_dirs": list(include_dirs),
                       "rules": list(rules)})


def tree(**extra):
    files = {
        "build.json": config(),
        "src/a.md": "alpha\n@include foot\n",
        "src/b.md": "beta\n",
        "vendor/inc/foot": "vendor foot\n",
        "out/notes.keep": "written by hand\n",
    }
    files.update(extra)
    return MemoryFS(files)


def built(**extra):
    fs = tree(**extra)
    Builder(fs).build()
    return fs


def visible(fs):
    return {p: fs.read(p) for p in fs.files() if not p.startswith(".build/")}


def assert_like_from_scratch(fs):
    """Guarantee 1: compare with a build of the same sources in an empty tree."""
    generated = {"gen/a.txt", "gen/b.txt", "gen/c.txt", "out/all.bundle"}
    fresh = MemoryFS({p: t for p, t in visible(fs).items() if p not in generated})
    Builder(fresh).build()
    assert visible(fs) == visible(fresh)


def test_deleted_source_is_removed_down_the_chain():
    fs = built()
    fs.delete("src/b.md")
    result = Builder(fs).build()
    assert result.removed == ["gen/b.txt"]
    assert "out/all.bundle" in result.built
    assert "beta" not in fs.read("out/all.bundle")
    assert_like_from_scratch(fs)


def test_renamed_source():
    fs = built()
    fs.write("src/c.md", fs.read("src/b.md"))
    fs.delete("src/b.md")
    Builder(fs).build()
    assert not fs.exists("gen/b.txt")
    assert_like_from_scratch(fs)


def test_last_source_gone_removes_the_bundle_too():
    fs = built()
    fs.delete("src/a.md")
    fs.delete("src/b.md")
    result = Builder(fs).build()
    assert sorted(result.removed) == ["gen/a.txt", "gen/b.txt", "out/all.bundle"]
    assert fs.exists("out/notes.keep")
    assert Builder(fs).outputs() == []


def test_renaming_a_rule_keeps_its_outputs():
    fs = built()
    fs.write("build.json", config(rules=(BUNDLE, dict(PAGES, name="articles"))))
    Builder(fs).build()
    assert_like_from_scratch(fs)


def test_changed_output_path_removes_the_old_one():
    fs = built()
    moved = dict(BUNDLE, output="out/site.bundle")
    fs.write("build.json", config(rules=(moved, PAGES)))
    Builder(fs).build()
    assert not fs.exists("out/all.bundle")
    assert fs.exists("out/site.bundle")


def test_removed_path_is_forgotten():
    fs = built()
    fs.write("build.json", config(rules=(PAGES,)))
    Builder(fs).build()
    assert not fs.exists("out/all.bundle")
    fs.write("out/all.bundle", "mine now\n")
    Builder(fs).build()
    assert fs.read("out/all.bundle") == "mine now\n"


@pytest.mark.parametrize("new_config", [
    config(site="Manual"),
    config(rules=(dict(BUNDLE, args={}), PAGES)),
])
def test_changed_arguments_and_variables(new_config):
    fs = built()
    fs.write("build.json", new_config)
    assert not Builder(fs).plan().is_empty()
    Builder(fs).build()
    assert_like_from_scratch(fs)


@pytest.mark.parametrize("shadow", ["inc/foot", "src/foot"])
def test_new_file_that_now_wins_an_include(shadow):
    fs = built()
    fs.write(shadow, "new foot\n")
    assert "gen/a.txt" in Builder(fs).plan().build
    result = Builder(fs).build()
    assert "gen/b.txt" not in result.built
    assert "new foot" in fs.read("gen/a.txt")
    assert_like_from_scratch(fs)


def test_removing_the_winner_falls_back():
    fs = built(**{"inc/foot": "local foot\n"})
    fs.delete("inc/foot")
    Builder(fs).build()
    assert "vendor foot" in fs.read("gen/a.txt")


def test_reordered_include_dirs():
    fs = built(**{"inc/foot": "local foot\n"})
    fs.write("build.json", config(include_dirs=("vendor/inc", "inc")))
    Builder(fs).build()
    assert "vendor foot" in fs.read("gen/a.txt")


def test_edited_output_is_restored():
    fs = built()
    original = fs.read("gen/b.txt")
    fs.write("gen/b.txt", "tampered")
    assert "gen/b.txt" in Builder(fs).plan().build
    Builder(fs).build()
    assert fs.read("gen/b.txt") == original


def test_nothing_to_do_after_rewriting_the_same_text():
    fs = built()
    fs.write("src/b.md", "beta\n")
    assert Builder(fs).plan().is_empty()
    result = Builder(fs).build()
    assert (result.built, result.removed) == ([], [])


def test_failed_target_leaves_no_output():
    rules = (dict(PAGES, command="check"), BUNDLE)
    fs = built(**{"build.json": config(rules=rules)})
    fs.write("src/a.md", "FIXME\n")
    fs.delete("src/b.md")
    with pytest.raises(BuildError):
        Builder(fs).build()
    assert not fs.exists("gen/a.txt")
    assert not fs.exists("gen/b.txt")
    assert "gen/a.txt" not in Builder(fs).outputs()
    fs.write("src/a.md", "alpha\n")
    Builder(fs).build()
    assert_like_from_scratch(fs)


def test_missing_include_after_a_good_build():
    fs = built()
    fs.delete("vendor/inc/foot")
    assert "gen/a.txt" in Builder(fs).plan().build
    with pytest.raises(BuildError):
        Builder(fs).build()
    assert not fs.exists("gen/a.txt")


def test_plan_reports_removals_and_changes_nothing():
    fs = built()
    fs.delete("src/b.md")
    before = {p: fs.read(p) for p in fs.files()}
    plan = Builder(fs).plan()
    assert plan.remove == ["gen/b.txt"]
    assert plan.build == ["out/all.bundle"]
    assert {p: fs.read(p) for p in fs.files()} == before


def test_watcher_notices_a_deletion():
    fs = built()
    watcher = Watcher(Builder(fs))
    fs.delete("src/b.md")
    assert watcher.tick() is not None
    assert not fs.exists("gen/b.txt")
    assert watcher.tick() is None


def test_release_has_no_leftovers():
    fs = built()
    package(fs, Builder(fs))
    fs.delete("src/b.md")
    Builder(fs).build()
    assert package(fs, Builder(fs)) == ["gen/a.txt", "out/all.bundle"]
    assert not fs.exists("dist/gen/b.txt")


def interrupted(changes, prepare):
    """A tree whose build died after `changes` filesystem changes, or None."""
    fs = built()
    prepare(fs)
    fs.crash_after(changes)
    try:
        Builder(fs).build()
    except SimulatedCrash:
        fs.restart()
        return fs
    return None


def add_and_edit(fs):
    fs.write("src/c.md", "gamma\n")
    fs.write("src/b.md", "beta two\n")


def every_crash_point(prepare):
    for changes in range(200):
        fs = interrupted(changes, prepare)
        if fs is None:
            return
        yield fs
    raise AssertionError("build never finished")


@pytest.mark.parametrize("afterwards", [
    lambda fs: None,
    lambda fs: fs.delete("src/c.md"),
    lambda fs: fs.write("src/b.md", "beta\n"),
], ids=["rerun", "delete-new-source", "revert-edit"])
def test_crash_anywhere_then_build(afterwards):
    for fs in every_crash_point(add_and_edit):
        afterwards(fs)
        Builder(fs).build()
        assert_like_from_scratch(fs)


def test_crash_while_removing():
    for fs in every_crash_point(lambda fs: fs.delete("src/b.md")):
        Builder(fs).build()
        assert_like_from_scratch(fs)


def test_release_after_a_crash_lists_only_complete_files():
    for fs in every_crash_point(add_and_edit):
        builder = Builder(fs)
        for path in builder.outputs():
            assert fs.exists(path)
        package(fs, builder)


def test_clean_after_a_crash_leaves_no_generated_file():
    for fs in every_crash_point(add_and_edit):
        clean(fs)
        left = [p for p in fs.files() if p.startswith(("gen/", "out/", ".build/"))]
        assert left == ["out/notes.keep"]
