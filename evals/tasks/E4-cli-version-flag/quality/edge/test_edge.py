import pytest

from tinytool.cli import main


def exit_status(argv):
    try:
        return main(argv)
    except SystemExit as exc:
        return exc.code


@pytest.mark.parametrize(
    "argv",
    [["hello"], ["bogus"]],
    ids=["hello-without-name", "unknown-subcommand"],
)
def test_broken_or_unknown_command_is_still_an_error(argv):
    assert exit_status(argv) not in (0, None)
