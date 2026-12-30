"""Writes rows of a table to a CSV value."""
import csv
import io

from .errors import LeaseHeld, StaleLease


def format_row(row):
    """One CSV line, with the usual quoting."""
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerow(row)
    return out.getvalue()


class CsvExporter:
    def __init__(self, name, manager, storage):
        self.name = name
        self.manager = manager
        self.storage = storage

    def export(self, resource, target, header, rows):
        """Store `rows` (any iterable, possibly slow) as `target`.

        Returns "exported", "busy" or "superseded".
        """
        try:
            lease = self.manager.acquire(resource, self.name)
        except LeaseHeld:
            return "busy"
        try:
            with self.storage.open_writer(lease, target) as out:
                out.write(format_row(header))
                for row in rows:
                    out.write(format_row(row))
        except StaleLease:
            return "superseded"
        self.manager.release(lease)
        return "exported"
