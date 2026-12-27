"""Command line front end (runs against the stand-in gateway)."""
import argparse
import sys
import time

from .gateway import Gateway
from .loader import BatchError, load_batch
from .preview import render
from .report import summary
from .runner import Runner
from .templates import euros


def main(argv=None):
    parser = argparse.ArgumentParser(prog="payouts")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("file")
    run.add_argument("--state-dir", default="state")
    show = sub.add_parser("summary")
    show.add_argument("batch_id")
    show.add_argument("--state-dir", default="state")
    look = sub.add_parser("preview")
    look.add_argument("file")
    args = parser.parse_args(argv)
    if args.cmd == "preview":
        try:
            print(render(load_batch(args.file)))
        except (BatchError, ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.cmd == "run":
        try:
            batch = load_batch(args.file)
        except (BatchError, ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        statuses = Runner(Gateway(time.time), args.state_dir, time.time, time.sleep).run(batch)
        for item_id, status in statuses.items():
            print(f"{item_id}: {status}")
        return 0 if all(s == "done" for s in statuses.values()) else 1
    data = summary(args.state_dir, args.batch_id)
    print(f"{data['payments']} payments, {euros(data['paid_cents'])}, {data['receipts']} receipts")
    for key in ("failed", "conflicts"):
        if data[key]:
            print(f"{key}: {', '.join(data[key])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
