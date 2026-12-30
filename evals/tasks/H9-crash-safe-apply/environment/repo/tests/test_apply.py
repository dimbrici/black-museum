import tempfile
import unittest

from changekit import (Applier, ChangeSet, Delete, FileSystem, History,
                       PreconditionFailed, Write)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fs = FileSystem(tmp.name)
        self.fs.write("a.txt", "a")

    def test_apply(self):
        cs = ChangeSet("1", [Write("d/b.txt", "b"), Delete("a.txt")])
        self.assertEqual(Applier(self.fs).apply(cs), "applied")
        self.assertEqual(self.fs.read("d/b.txt"), "b")
        self.assertIsNone(self.fs.read("a.txt"))
        self.assertEqual(History(self.fs).applied(), ["1"])

    def test_precondition(self):
        cs = ChangeSet("1", [Write("a.txt", "x", expect="other")])
        with self.assertRaises(PreconditionFailed):
            Applier(self.fs).apply(cs)
        self.assertEqual(self.fs.read("a.txt"), "a")

    def test_nothing_to_recover(self):
        self.assertIsNone(Applier(self.fs).recover())


if __name__ == "__main__":
    unittest.main()
