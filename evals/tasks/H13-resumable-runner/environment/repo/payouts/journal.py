"""Append-only record of what a batch has done: one JSON object per line."""
import json
import os
from pathlib import Path


class Journal:
    def __init__(self, path):
        self.path = Path(path)

    def append(self, record):
        """Write one record and make sure it is on disk. A crash during the
        write can leave only the first part of the line in the file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def records(self):
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]


def journal_for(state_dir, batch_id):
    return Journal(Path(state_dir) / f"{batch_id}.journal")
