"""A well-behaved worker, for demos and tests."""
from .events import (FAILED_EVENT, LOG, PROGRESS, STARTED, SUCCEEDED_EVENT,
                     Event)


class SimulatedWorker:
    def __init__(self, lease, clock):
        self.lease = lease
        self.clock = clock
        self._seq = 0

    def event(self, type, units=0, **data):
        self._seq += 1
        return Event(self.lease.job_id, self.lease.attempt,
                     self.lease.worker_id, self._seq, type, self.clock(),
                     data, units)

    def run(self, lines, result=None, error=None):
        """The full stream of events for one attempt."""
        yield self.event(STARTED)
        for i, line in enumerate(lines, 1):
            yield self.event(LOG, units=1, line=line)
            yield self.event(PROGRESS, percent=100 * i // (len(lines) + 1))
        if error is None:
            yield self.event(SUCCEEDED_EVENT, result=result)
        else:
            yield self.event(FAILED_EVENT, error=error)
