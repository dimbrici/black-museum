import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import commit_all, make_repo, run_script, write

SCRIPT = "check_spec_refs.py"


def spec(repo, text, name="s.md"):
    write(os.path.join(repo, ".planning", "specs", name), text)


def run(repo, *args):
    return run_script(SCRIPT, repo, *args)


def missing(res):
    return [l for l in res.stdout.splitlines() if l.startswith("MISSING")]


def plain_repo(tmp_path):
    repo = str(tmp_path / "repo")
    write(os.path.join(repo, "src", "a.py"), "one\ntwo\nthree\n")
    return repo


def test_found_and_missing_paths(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "See `src/a.py` and `src/gone.py` and `README.md`.\n")
    res = run(repo)
    assert res.returncode == 1
    assert missing(res) == [
        "MISSING path .planning/specs/s.md:1 src/gone.py: no such file or directory",
        "MISSING path .planning/specs/s.md:1 README.md: no such file or directory",
    ]
    assert "check_spec_refs: 2 missing of 3 references in 1 spec file(s)" in res.stdout


def test_directory_counts_as_found(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`src/`\n")
    assert run(repo).returncode == 0


def test_line_suffixes(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`src/a.py:2` `src/a.py:2-3` `src/a.py#L3` `src/a.py#L1-L3`\n")
    assert run(repo).returncode == 0
    spec(repo, "`src/a.py:4` `src/a.py:1-9` `src/a.py#L7`\n")
    res = run(repo)
    assert res.returncode == 1
    assert len(missing(res)) == 3
    assert "src/a.py:4: file has 3 lines" in res.stdout
    assert "src/a.py:1-9: file has 3 lines" in res.stdout


def test_link_targets_relative_to_spec_then_repo(tmp_path):
    repo = plain_repo(tmp_path)
    write(os.path.join(repo, ".planning", "specs", "sub", "other.md"), "x\n")
    spec(
        repo,
        "[a](sub/other.md) [b](src/a.py#L2) [c](nope.md) [d](#anchor)\n"
        "[e](https://example.com/x.md) [f](mailto:a@b.c)\n",
    )
    res = run(repo)
    assert missing(res) == [
        "MISSING path .planning/specs/s.md:1 nope.md: no such file or directory"
    ]
    assert "of 3 references" in res.stdout


def test_urls_globs_flags_and_plain_words_ignored(tmp_path):
    repo = plain_repo(tmp_path)
    spec(
        repo,
        "`https://example.com/a.py` `src/*.py` `src/<x>.py` `{a,b}/c.py` `$HOME/x.py` "
        "`--flag/x` `word` `two words/x.py` `a?b/c`\n",
    )
    res = run(repo)
    assert res.returncode == 0
    assert "0 missing of 0 references" in res.stdout


def test_fenced_code_ignored(tmp_path):
    repo = plain_repo(tmp_path)
    spec(
        repo,
        "```\n`gone/a.py`\n```\n~~~\n`gone/b.py`\n~~~\n`gone/c.py`\n",
    )
    res = run(repo)
    assert missing(res) == [
        "MISSING path .planning/specs/s.md:7 gone/c.py: no such file or directory"
    ]


def test_dedupe_per_spec_first_line(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "x\n`gone.py`\n`gone.py` again\n")
    spec(repo, "`gone.py`\n", name="t.md")
    res = run(repo)
    assert missing(res) == [
        "MISSING path .planning/specs/s.md:2 gone.py: no such file or directory",
        "MISSING path .planning/specs/t.md:1 gone.py: no such file or directory",
    ]
    assert "2 missing of 2 references in 2 spec file(s)" in res.stdout


def test_symbols_in_git_repo(tmp_path):
    repo = make_repo(str(tmp_path))
    write(os.path.join(repo, "src", "a.py"), "def load():\n    pass\n\nclass Brief:\n    def build(self): pass\n")
    commit_all(repo)
    spec(repo, "`load()` `package_file.load()` `Brief.build()` `vanished()` `x.Ghost.call()`\n")
    res = run(repo)
    assert res.returncode == 1
    assert missing(res) == [
        "MISSING symbol .planning/specs/s.md:1 vanished(): not found in tracked code",
        "MISSING symbol .planning/specs/s.md:1 x.Ghost.call(): not found in tracked code",
    ]


def test_symbol_only_in_planning_is_missing(tmp_path):
    repo = make_repo(str(tmp_path))
    spec(repo, "`onlyhere()`\n")
    assert run(repo).returncode == 1


def test_symbols_skipped_outside_git(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`vanished()` `src/a.py`\n")
    res = run(repo)
    assert res.returncode == 0
    assert "not a git repo" in res.stdout
    assert "0 missing of 1 references" in res.stdout


def test_no_specs_dir(tmp_path):
    repo = plain_repo(tmp_path)
    res = run(repo)
    assert res.returncode == 0
    assert res.stdout.strip() == "check_spec_refs: no specs in .planning/specs or docs/SPEC.md"


def test_default_scan_reads_the_specs_folder_and_the_rules(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`src/a.py`\n")
    write(os.path.join(repo, "docs", "SPEC.md"), "`gone.py`\n")
    res = run(repo)
    assert res.returncode == 1
    assert missing(res) == [
        "MISSING path docs/SPEC.md:1 gone.py: no such file or directory"
    ]
    assert "check_spec_refs: 1 missing of 2 references in 2 spec file(s)" in res.stdout


def test_default_scan_reads_the_rules_without_a_specs_folder(tmp_path):
    repo = plain_repo(tmp_path)
    write(os.path.join(repo, "docs", "SPEC.md"), "`gone.py`\n")
    res = run(repo)
    assert res.returncode == 1
    assert missing(res) == [
        "MISSING path docs/SPEC.md:1 gone.py: no such file or directory"
    ]
    assert "1 missing of 1 references in 1 spec file(s)" in res.stdout


def test_default_scan_leaves_other_documents_alone(tmp_path):
    repo = plain_repo(tmp_path)
    write(os.path.join(repo, "docs", "SPEC.md"), "`src/a.py`\n")
    write(os.path.join(repo, "docs", "guide.md"), "`gone.py`\n")
    res = run(repo)
    assert res.returncode == 0
    assert "0 missing of 1 references in 1 spec file(s)" in res.stdout


def test_specs_flag_scans_only_the_given_file(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`old_gone.py`\n")
    write(os.path.join(repo, "docs", "SPEC.md"), "`new_gone.py`\n")
    res = run(repo, "--specs", "docs/SPEC.md")
    assert res.returncode == 1
    assert missing(res) == [
        "MISSING path docs/SPEC.md:1 new_gone.py: no such file or directory"
    ]
    assert "1 missing of 1 references in 1 spec file(s)" in res.stdout
    assert "old_gone.py" not in res.stdout


def test_custom_specs_dir_and_recursion(tmp_path):
    repo = plain_repo(tmp_path)
    write(os.path.join(repo, "docs", "deep", "x.md"), "`gone.py`\n")
    res = run(repo, "--specs", "docs")
    assert res.returncode == 1
    assert "MISSING path docs/deep/x.md:1 gone.py" in res.stdout


def test_out_file(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`gone.py` and `src/a.py:9`\n")
    res = run(repo, "--out", "out/dir/r.md")
    assert res.returncode == 1
    with open(os.path.join(repo, "out", "dir", "r.md"), encoding="utf-8") as fh:
        text = fh.read()
    today = datetime.date.today().isoformat()
    assert text.startswith(f"# Spec reference check {today}\n")
    assert "check_spec_refs: 2 missing of 2 references in 1 spec file(s)" in text
    assert "| Spec | Kind | Reference | Problem |" in text
    assert "| .planning/specs/s.md:1 | path | gone.py | no such file or directory |" in text
    assert "| .planning/specs/s.md:1 | path | src/a.py:9 | file has 3 lines |" in text


def test_out_file_when_clean(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`src/a.py`\n")
    assert run(repo, "--out", "r.md").returncode == 0
    with open(os.path.join(repo, "r.md"), encoding="utf-8") as fh:
        assert "No missing references." in fh.read()


def test_usage_errors(tmp_path):
    assert run_script(SCRIPT).returncode == 2
    assert run(str(tmp_path / "nope")).returncode == 2
    assert run(plain_repo(tmp_path), "--bogus").returncode == 2


def test_code_span_path_relative_to_spec_dir(tmp_path):
    repo = plain_repo(tmp_path)
    write(os.path.join(repo, ".planning", "specs", "x", "notes.md"), "notes\n")
    spec(repo, "See `notes.md`.\n", name="x/s.md")
    assert run(repo).returncode == 0


def test_bare_file_name_found_anywhere_in_repo(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "`a.py` and `nope.py`\n")
    res = run(repo)
    assert missing(res) == ["MISSING path .planning/specs/s.md:1 nope.py: no such file or directory"]


def test_version_numbers_are_not_paths(tmp_path):
    repo = plain_repo(tmp_path)
    spec(repo, "Tag `v1.2.3` or `v1.2.3-rc.1`.\n")
    res = run(repo)
    assert res.returncode == 0
    assert "0 missing of 0 references" in res.stdout


def test_partial_path_matches_the_end_of_a_repo_path(tmp_path):
    repo = plain_repo(tmp_path)
    write(os.path.join(repo, "pkg", "deep", "b.md"), "b\n")
    spec(repo, "`deep/b.md`, `deep/` and `other/b.md`\n")
    res = run(repo)
    assert missing(res) == ["MISSING path .planning/specs/s.md:1 other/b.md: no such file or directory"]


EXAMPLE_SPEC = """# Billing

## Invoices

Invoices are read by `load_invoice()` in `src/billing/invoice.py`.
The total is computed by `total()` (see `src/billing/invoice.py:5-6`).
Discounts are applied by `apply_discount()` in `src/billing/discount.py`.
The rounding rule lives at `src/billing/invoice.py:40`.
Export formats are described in [the export spec](export.md).

```python
# fenced code is skipped: `src/not/checked.py`
```

Ignored: `*.py` globs, `--dry-run` flags, `v1.2.3` versions, https://example.com links.
"""


def test_worked_example(tmp_path):
    """The worked example in the drift-check PR body."""
    repo = make_repo(tmp_path)
    write(os.path.join(repo, "src", "billing", "invoice.py"),
          "def load_invoice(path):\n    return path\n\n\ndef total(lines):\n    return sum(lines)\n")
    commit_all(repo, "billing")
    spec(repo, EXAMPLE_SPEC, name="billing.md")
    res = run(repo)
    assert res.returncode == 1
    assert missing(res) == [
        "MISSING symbol .planning/specs/billing.md:7 apply_discount(): not found in tracked code",
        "MISSING path .planning/specs/billing.md:7 src/billing/discount.py: no such file or directory",
        "MISSING path .planning/specs/billing.md:8 src/billing/invoice.py:40: file has 6 lines",
        "MISSING path .planning/specs/billing.md:9 export.md: no such file or directory",
    ]
    assert "check_spec_refs: 4 missing of 8 references in" in res.stdout
