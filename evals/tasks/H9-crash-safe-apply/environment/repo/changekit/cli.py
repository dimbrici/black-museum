"""``python -m changekit.cli ROOT MANIFEST | ROOT --recover``."""
import sys

from .applier import Applier
from .errors import ChangeError
from .fs import FileSystem
from .manifest import loads
from .preview import preview


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    applier = Applier(FileSystem(argv[0]))
    try:
        if argv[1] == "--recover":
            print(applier.recover() or "nothing to recover")
        else:
            with open(argv[1], encoding="utf-8") as fh:
                changeset = loads(fh.read())
            print(preview(changeset))
            print(applier.apply(changeset))
    except ChangeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
