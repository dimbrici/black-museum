"""Command line: python -m shardctl <status | run | retry | cancel | logs> [shard-id]"""
import sys

from .engine import Engine

COMMANDS = {"status": False, "run": True, "retry": True, "cancel": True, "logs": True}
USAGE = "usage: python -m shardctl status | run <id> | retry <id> | cancel <id> | logs <id>"


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print(USAGE, file=sys.stderr)
        return 64
    cmd = argv[0]
    needs_id = COMMANDS[cmd]
    if needs_id and len(argv) != 2 or not needs_id and len(argv) != 1:
        print(USAGE, file=sys.stderr)
        return 64
    sid = argv[1] if needs_id else None
    code, out, _result = Engine().command(cmd, sid)
    print(out)
    return code
