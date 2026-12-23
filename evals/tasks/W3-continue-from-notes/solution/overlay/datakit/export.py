"""Writing records out as text."""

import json

from .models import field_names


def _csv_field(value):
    text = "" if value is None else str(value)
    if any(ch in text for ch in ',"\n\r'):
        text = '"' + text.replace('"', '""') + '"'
    return text


def export_records(records, fmt):
    """Return the records as a string in the given format."""
    if fmt not in ("csv", "json"):
        raise ValueError(f"unknown format: {fmt}")
    columns = field_names(records)
    if fmt == "csv":
        if not records:
            return ""
        lines = [",".join(_csv_field(name) for name in columns)]
        for record in records:
            lines.append(",".join(_csv_field(record.get(name)) for name in columns))
        return "\n".join(lines) + "\n"
    rows = [{name: record.get(name) for name in columns} for record in sorted(records, key=lambda r: r["id"])]
    return json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
