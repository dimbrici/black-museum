"""Which change sets have been applied: ``.ck/history``, one id per line."""

PATH = ".ck/history"
TMP = ".ck/history.tmp"


class History:
    def __init__(self, fs):
        self.fs = fs

    def applied(self):
        text = self.fs.read(PATH)
        return text.split("\n")[:-1] if text else []

    def contains(self, changeset_id):
        return changeset_id in self.applied()

    def record(self, changeset_id):
        if self.contains(changeset_id):
            return
        self.fs.makedirs(".ck")
        self.fs.write(TMP, (self.fs.read(PATH) or "") + changeset_id + "\n")
        self.fs.replace(TMP, PATH)
