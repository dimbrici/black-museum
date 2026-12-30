import unittest

from dispatch import SUCCEEDED, Tracker, rebuild
from dispatch.simulator import SimulatedWorker


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.tracker = Tracker(lambda: self.now)

    def test_happy_path(self):
        self.tracker.submit("j")
        worker = SimulatedWorker(self.tracker.assign("j", "w1"), lambda: self.now)
        for event in worker.run(["a", "b"], result=7):
            self.tracker.handle(event)
        job = self.tracker.job("j")
        self.assertEqual((job.state, job.result, job.units), (SUCCEEDED, 7, 2))
        self.assertEqual(job.log, ("a", "b"))

    def test_expiry_requeues(self):
        self.tracker.submit("j")
        self.tracker.assign("j", "w1")
        self.now = 31
        self.assertEqual(self.tracker.expire(), ["j"])
        self.assertEqual(self.tracker.assign("j", "w2").attempt, 2)

    def test_replay(self):
        self.tracker.submit("j")
        self.tracker.assign("j", "w1")
        other = rebuild(self.tracker.journal, clock=lambda: self.now)
        self.assertEqual(other.job("j"), self.tracker.job("j"))


if __name__ == "__main__":
    unittest.main()
