"""Where a batch had got to, so a rerun can carry on from there."""


def next_index(records):
    """Position in the batch of the first item still to do."""
    position = 0
    for record in records:
        if record["event"] == "checkpoint":
            position = record["next"]
    return position


def mark(journal, index):
    journal.append({"event": "checkpoint", "next": index + 1})
