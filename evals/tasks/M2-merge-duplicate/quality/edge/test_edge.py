"""Edge cases instruction.md states and the hidden tests do not cover."""
import pytest

from contentkit.slug import slugify


# sep is any non-empty string, including regex-special characters
@pytest.mark.parametrize("sep", ["\\", "\\1", "\\g", "+", "*", "(", "["])
def test_separator_is_used_as_written(sep):
    assert slugify("  Hello, World! ", sep=sep) == f"hello{sep}world"


# sep separates runs; a letter of a word that equals it is not a separator
def test_separator_that_is_also_a_letter_leaves_words_whole():
    assert slugify("box fox", sep="x") == "boxxfox"


def test_regex_special_separator_is_not_left_after_truncation():
    assert slugify("alpha beta", 6, sep="+") == "alpha"
