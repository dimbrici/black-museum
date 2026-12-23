"""Record helpers. A record is a plain dict with an integer `id`."""


def make_record(id, **fields):
    """Build a record; the id comes first so dumps stay readable."""
    record = {"id": id}
    record.update(fields)
    return record


def validate_record(record):
    """Raise ValueError unless record is a dict with an integer `id`."""
    if not isinstance(record, dict):
        raise ValueError("record must be a dict")
    if not isinstance(record.get("id"), int) or isinstance(record.get("id"), bool):
        raise ValueError("record needs an integer id")
    return record


def validate_all(records):
    for record in records:
        validate_record(record)
    return records


def field_names(records):
    """Every key used by the records, in order of first appearance."""
    names = []
    for record in records:
        for key in record:
            if key not in names:
                names.append(key)
    return names
