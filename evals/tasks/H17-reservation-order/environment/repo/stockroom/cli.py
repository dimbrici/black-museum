"""``python -m stockroom.cli STORE {stock|audit|replay FILE}``"""
import argparse
import sys

from . import reports
from .audit import audit
from .errors import StockroomError
from .inventory import Inventory
from .replay import replay_file
from .store import Store


def main(argv=None, *, out=None, clock=None):
    out = out or sys.stdout
    parser = argparse.ArgumentParser(prog="stockroom")
    parser.add_argument("store")
    parser.add_argument("command", choices=["stock", "audit", "replay"])
    parser.add_argument("file", nargs="?")
    args = parser.parse_args(argv)
    inventory = Inventory(Store(args.store), clock)
    try:
        if args.command == "stock":
            print(reports.stock_table(inventory), file=out)
        elif args.command == "audit":
            problems = audit(inventory)
            print("\n".join(problems) or "ok", file=out)
            return 1 if problems else 0
        else:
            if not args.file:
                parser.error("replay needs a file")
            result = replay_file(inventory, args.file)
            print(f"applied {result.applied}, duplicates {result.duplicates}, "
                  f"rejected {len(result.rejected)}", file=out)
            for item in result.rejected:
                print(f"line {item.line} ({item.event_id}): {item.reason}", file=out)
    except StockroomError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
