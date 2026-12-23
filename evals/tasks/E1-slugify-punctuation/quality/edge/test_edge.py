from textkit import slugify


def test_digits_are_kept():
    assert slugify("Room 101!") == "room-101"
