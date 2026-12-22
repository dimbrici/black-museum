#!/usr/bin/env python3
"""Publish a body file with gh, then print the PR text GitHub stored as JSON."""

import argparse
import subprocess
import sys
from pathlib import Path


def gh(*args):
    result = subprocess.run(["gh", *args], check=True, capture_output=True, text=True)
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create a draft assigned to you")
    edit = commands.add_parser("edit", help="edit an existing PR")
    for command in (create, edit):
        command.add_argument("--repo", required=True, help="owner/repo")
        command.add_argument("--body-file", required=True, type=Path)
    create.add_argument("--title", required=True)
    create.add_argument("--base", required=True)
    create.add_argument("--head", required=True)
    create.add_argument("--ready", action="store_true", help="create ready for review")
    edit.add_argument("pr", help="PR number or URL")
    edit.add_argument("--title")
    args = parser.parse_args()

    # Validate the file before any GitHub write. gh reads it without shell expansion.
    try:
        args.body_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        parser.error(f"cannot read body file: {exc}")

    options = ["--repo", args.repo, "--body-file", str(args.body_file)]
    if args.title is not None:
        options += ["--title", args.title]
    try:
        if args.command == "create":
            options += ["--base", args.base, "--head", args.head, "--assignee", "@me"]
            if not args.ready:
                options.append("--draft")
            pr = gh("pr", "create", *options)
        else:
            pr = args.pr
            gh("pr", "edit", pr, *options)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"PR write failed; inspect GitHub before retrying: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stderr, file=sys.stderr)
        return 1

    try:
        print(gh("pr", "view", pr, "--repo", args.repo, "--json", "url,title,body"))
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"PR was written ({pr}), but read-back failed: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stderr, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
