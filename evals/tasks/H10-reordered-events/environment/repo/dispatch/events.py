"""Messages sent by workers."""
from dataclasses import dataclass, field

STARTED = "started"
HEARTBEAT = "heartbeat"
PROGRESS = "progress"          # data: {"percent": int}
LOG = "log"                    # data: {"line": str}
SUCCEEDED_EVENT = "succeeded"  # data: {"result": ...}
FAILED_EVENT = "failed"        # data: {"error": str}

TYPES = (STARTED, HEARTBEAT, PROGRESS, LOG, SUCCEEDED_EVENT, FAILED_EVENT)


@dataclass(frozen=True)
class Event:
    """One report from a worker.

    ``attempt`` and ``worker_id`` come from the lease the worker was given.
    ``seq`` numbers the events of one attempt, in the order the worker produced
    them. ``sent_at`` is the dispatcher-synchronised time the worker sent it.
    ``units`` is compute usage since the previous event, billed to the job.
    """
    job_id: str
    attempt: int
    worker_id: str
    seq: int
    type: str
    sent_at: float
    data: dict = field(default_factory=dict)
    units: int = 0

    def __post_init__(self):
        if self.type not in TYPES:
            raise ValueError(f"unknown event type {self.type!r}")
