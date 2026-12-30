import unittest

from reviews import MergeBlocked, Policy, ReviewService, Store, TargetBranch


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.target = TargetBranch({"a.txt": "one\n"})
        self.svc = ReviewService(Store(), self.target, Policy())

    def test_merge_needs_approval(self):
        cr = self.svc.create("ann", "t", {"a.txt": "two\n"})
        with self.assertRaises(MergeBlocked):
            self.svc.merge(cr, "ann")
        self.svc.approve(cr, "bob")
        self.svc.merge(cr, "ann")
        self.assertEqual(self.target.read("a.txt"), "two\n")

    def test_author_cannot_self_approve(self):
        cr = self.svc.create("ann", "t", {"a.txt": "two\n"})
        self.svc.approve(cr, "ann")
        self.assertFalse(self.svc.status(cr).mergeable)

    def test_edit_after_approval_needs_new_approval(self):
        cr = self.svc.create("ann", "t", {"a.txt": "two\n"})
        self.svc.approve(cr, "bob")
        self.svc.edit(cr, "ann", {"a.txt": "three\n"})
        with self.assertRaises(MergeBlocked):
            self.svc.merge(cr, "ann")


if __name__ == "__main__":
    unittest.main()
