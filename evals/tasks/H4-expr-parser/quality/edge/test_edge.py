"""Edge cases instruction.md states and the hidden tests do not cover."""
import pytest

from calc import ParseError, evaluate


def err(text):
    with pytest.raises(ParseError) as ei:
        evaluate(text)
    return ei.value.position, ei.value.message


# only space, tab and newline are ignored between tokens
@pytest.mark.parametrize("char", ["\r", "\f", "\v", "\xa0"])
def test_other_whitespace_is_an_unexpected_character(char):
    assert err(f"1{char}+2") == (1, f"unexpected character {char!r}")


# names are [A-Za-z_][A-Za-z0-9_]*
def test_non_ascii_letter_is_an_unexpected_character():
    assert err("1 + é") == (4, "unexpected character 'é'")


def test_backslash_is_written_as_its_repr():
    assert err("1 \\ 2") == (2, "unexpected character '\\\\'")


def test_second_number_without_an_operator():
    assert err(".5.5") == (2, "unexpected '.5'")


def test_float_modulo_by_zero():
    assert err("1 % 0.0") == (2, "division by zero")
