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
        # never glue a record onto what a crash left unfinished
        lead = ""
        if self.path.exists() and self.path.stat().st_size:
            with self.path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    lead = "\n"
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(lead + json.dumps(record, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def records(self):
        if not self.path.exists():
            return []
        records = []
        with self.path.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # a torn write
        return records


def journal_for(state_dir, batch_id):
    return Journal(Path(state_dir) / f"{batch_id}.journal")
