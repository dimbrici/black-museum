"""``python -m layercfg.cli show [--file PATH]... [--set key=json]... [--profile NAME]``"""
import argparse
import json
import sys

from . import report
from .errors import ConfigError
from .loader import Loader
from .schema import Field, Schema

APP_SCHEMA = Schema({
    "name": Field(str, default="app"),
    "debug": Field(bool, default=False),
    "db.host": Field(str, default="localhost"),
    "db.port": Field(int, default=5432),
    "db.password": Field(str, secret=True),
    "log.level": Field(str, default="info"),
    "plugins": Field(list, default=["core"]),
    "labels": Field(dict, default={}),
})


def parse_overrides(pairs):
    tree = {}
    for pair in pairs:
        key, sep, text = pair.partition("=")
        if not sep:
            raise ConfigError(f"--set needs key=value, got {pair!r}")
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            value = text
        *parents, leaf = key.split(".")
        node = tree
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = value
    return tree


def main(argv=None, *, env=None, out=None, schema=APP_SCHEMA):
    out = out or sys.stdout
    parser = argparse.ArgumentParser(prog="layercfg")
    parser.add_argument("command", choices=["show"])
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--set", action="append", default=[], dest="pairs")
    parser.add_argument("--profile")
    args = parser.parse_args(argv)
    try:
        loader = Loader(schema, args.file, env=env, overrides=parse_overrides(args.pairs),
                        profile=args.profile)
        print(report.render(loader.load(), schema), file=out)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
