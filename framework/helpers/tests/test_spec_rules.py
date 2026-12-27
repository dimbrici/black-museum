import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pkgtest import commit_all, git, make_repo, write

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import spec_rules


def test_parse_reads_rules_in_file_order_and_ignores_other_text():
    text = (
        "# Notes\n\n"
        "not a rule\n\n"
        "## R3: Merges need a review\n"
        "The first line.\n"
        "### Details\n"
        "A nested detail.\n\n"
        "## Other heading\n"
        "ignored\n\n"
        "### R7: Output stays clean\n"
        "Second rule.\n\n"
    )
    rules = spec_rules.parse(text)
    assert list(rules) == ["R3", "R7"]
    assert rules["R3"] == (
        "## R3: Merges need a review\n"
        "The first line.\n"
        "### Details\n"
        "A nested detail."
    )
    assert rules["R7"] == "### R7: Output stays clean\nSecond rule."


def test_parse_ends_a_section_at_the_same_or_a_higher_heading():
    text = (
        "## R1: Top rule\n"
        "body\n"
        "### Lower heading\n"
        "still inside\n"
        "# A higher heading\n"
        "outside\n"
        "## R2: Another\n"
        "second\n"
        "### lower\n"
        "also inside\n"
        "## Another plain heading\n"
        "ignored\n"
    )
    rules = spec_rules.parse(text)
    assert rules["R1"] == (
        "## R1: Top rule\nbody\n### Lower heading\nstill inside"
    )
    assert rules["R2"] == "## R2: Another\nsecond\n### lower\nalso inside"


def test_parse_ignores_headings_inside_fenced_code_blocks():
    text = (
        "```\n"
        "## R9: Not a rule\n"
        "```\n"
        "~~~text\n"
        "## R10: Not a rule either\n"
        "~~~\n"
        "## R1: Real rule\n"
        "Real body.\n"
        "```\n"
        "## R11: Also not a rule\n"
        "```\n"
        "After the fence.\n"
    )
    rules = spec_rules.parse(text)
    assert list(rules) == ["R1"]
    assert rules["R1"] == (
        "## R1: Real rule\nReal body.\n```\n## R11: Also not a rule\n```\nAfter the fence."
    )


def test_parse_refuses_missing_rule_and_names_the_path():
    with pytest.raises(spec_rules.SpecError) as exc:
        spec_rules.parse("# Notes\n\nNo rules here.\n")
    message = str(exc.value)
    assert ".planning/spec/SPEC.md" in message
    assert "no rule" in message.lower()


def test_parse_refuses_a_double_id_and_names_the_id():
    with pytest.raises(spec_rules.SpecError) as exc:
        spec_rules.parse("## R2: One\nbody\n## R2: Two\nother\n")
    message = str(exc.value)
    assert ".planning/spec/SPEC.md" in message
    assert "R2" in message
    assert "twice" in message.lower()


def _section_text(heading, body):
    lines = [heading, *body]
    while lines and lines[-1].strip() == "":
        lines.pop()
    return "\n".join(lines)


def _fenced_lines(rng):
    marker = rng.choice(["```", "~~~"])
    out = [marker, "text in code", "## R999: fake rule in code"]
    if rng.random() < 0.5:
        out.append("### R998: another fake rule")
    out.append("more code")
    out.append(marker)
    return out


def _plain_lines(rng, count):
    words = ["alpha", "beta", "gamma", "delta", "text", "between"]
    out = []
    for _ in range(count):
        out.append(" ".join(rng.choice(words) for _ in range(rng.randint(1, 4))))
    return out


def _noise_lines(rng, rule_level=None):
    """Text, other headings and fenced code, never a heading that is a rule."""
    out = []
    for _ in range(rng.randint(0, 3)):
        kind = rng.choice(["text", "blank", "heading", "fence"])
        if kind == "text":
            out.extend(_plain_lines(rng, rng.randint(1, 2)))
        elif kind == "blank":
            out.append("")
        elif kind == "heading" and rule_level != 6:
            level = rng.randint(1, 6)
            if rule_level is not None:
                level = rng.randint(rule_level + 1, 6)
            out.append("#" * level + " Other heading " + str(rng.randint(1, 20)))
        else:
            out.extend(_fenced_lines(rng))
    return out


def test_parse_property_reads_every_generated_rule_whole_and_in_order():
    words = ["review", "merge", "output", "clean", "rule", "keeps", "holding"]
    for seed in range(20):
        rng = random.Random(seed)
        for _ in range(3):
            count = rng.randint(1, 6)
            ids = [f"R{n}" for n in rng.sample(range(1, 200), count)]
            expected = {}
            text_lines = []
            # Arbitrary text, headings and fenced code before the first rule.
            text_lines.extend(_noise_lines(rng))
            for number, rule_id in enumerate(ids):
                level = rng.randint(1, 6)
                name = " ".join(rng.choice(words) for _ in range(rng.randint(1, 4)))
                heading = "#" * level + f" {rule_id}: {name}"
                body = []
                for _ in range(rng.randint(1, 4)):
                    body.extend(_noise_lines(rng, level))
                # Sometimes end the body with blank lines, which parse removes.
                if rng.random() < 0.5:
                    body.extend([""] * rng.randint(1, 3))
                expected[rule_id] = _section_text(heading, body)
                text_lines.append(heading)
                text_lines.extend(body)
                if number < len(ids) - 1:
                    # A level-1 heading always ends the previous rule's section.
                    text_lines.append("# Between rules")
                    text_lines.extend(_noise_lines(rng))
            rules = spec_rules.parse("\n".join(text_lines) + "\n")
            assert list(rules) == ids
            assert rules == expected


def _spec_text(rule_id, body):
    return f"## {rule_id}: A rule\n{body}\n"


def test_load_returns_empty_when_there_is_no_file(tmp_path):
    repo = make_repo(str(tmp_path))
    pkg = {"branch": "pkg/T1", "owned_paths": ["src/a.py"]}
    assert spec_rules.load(repo, pkg) == {}


def test_load_reads_the_working_tree_file(tmp_path):
    repo = make_repo(str(tmp_path))
    write(
        os.path.join(repo, ".planning", "spec", "SPEC.md"),
        _spec_text("R1", "Working tree body."),
    )
    pkg = {"branch": "pkg/T1", "owned_paths": ["src/a.py"]}
    rules = spec_rules.load(repo, pkg)
    assert rules["R1"] == "## R1: A rule\nWorking tree body."


def test_load_reads_the_branch_version_when_the_package_owns_the_spec(tmp_path):
    repo = make_repo(str(tmp_path))
    git(repo, "checkout", "-q", "-b", "pkg/T1")
    write(
        os.path.join(repo, ".planning", "spec", "SPEC.md"),
        _spec_text("R2", "Branch body."),
    )
    git(repo, "add", ".planning/spec/SPEC.md")
    git(repo, "commit", "-q", "-m", "rules")
    git(repo, "checkout", "-q", "main")
    write(
        os.path.join(repo, ".planning", "spec", "SPEC.md"),
        _spec_text("R1", "Main working tree body."),
    )
    owning = {"branch": "pkg/T1", "owned_paths": [".planning/spec/SPEC.md"]}
    rules = spec_rules.load(repo, owning)
    assert list(rules) == ["R2"]
    assert rules["R2"] == "## R2: A rule\nBranch body."

    not_owning = {"branch": "pkg/T1", "owned_paths": ["src/a.py"]}
    rules = spec_rules.load(repo, not_owning)
    assert list(rules) == ["R1"]
    assert rules["R1"] == "## R1: A rule\nMain working tree body."


def test_load_falls_back_to_the_working_tree_when_the_owning_branch_lacks_the_file(tmp_path):
    repo = make_repo(str(tmp_path))
    git(repo, "checkout", "-q", "-b", "pkg/T1")
    write(os.path.join(repo, "src", "a.py"), "one\n")
    commit_all(repo)
    git(repo, "checkout", "-q", "main")
    write(
        os.path.join(repo, ".planning", "spec", "SPEC.md"),
        _spec_text("R1", "Working tree body."),
    )
    owning = {"branch": "pkg/T1", "owned_paths": [".planning/spec/SPEC.md"]}
    rules = spec_rules.load(repo, owning)
    assert list(rules) == ["R1"]
