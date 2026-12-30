"""The build database: what the tool has generated, and from what."""
import hashlib
import json

STATE_PATH = ".build/state.json"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class State:
    """One record per generated output file.

    A record is a dict; what is in it is the builder's business. Everything that
    wants to know which files the tool generated asks `outputs()`.
    """

    def __init__(self, fs, records=None):
        self.fs = fs
        self.records = records if records is not None else {}

    @classmethod
    def load(cls, fs):
        if not fs.exists(STATE_PATH):
            return cls(fs)
        data = json.loads(fs.read(STATE_PATH))
        return cls(fs, data.get("outputs", {}))

    def save(self):
        data = {"version": 1, "outputs": self.records}
        self.fs.write(STATE_PATH, json.dumps(data, indent=1, sort_keys=True))

    def outputs(self):
        """Paths of the files the tool has generated, sorted."""
        return sorted(self.records)
