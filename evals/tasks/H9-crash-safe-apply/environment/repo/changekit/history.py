"""Which change sets have been applied: ``.ck/history``, one id per line."""

PATH = ".ck/history"


class History:
    def __init__(self, fs):
        self.fs = fs

    def applied(self):
        text = self.fs.read(PATH)
        return text.splitlines() if text else []

    def contains(self, changeset_id):
        return changeset_id in self.applied()

    def record(self, changeset_id):
        self.fs.makedirs(".ck")
        self.fs.append(PATH, changeset_id + "\n")
