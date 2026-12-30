"""Job records and the read-only views handed to callers."""
from dataclasses import dataclass, field

QUEUED = "queued"
RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCELLED = "cancelled"

FINAL = (SUCCEEDED, FAILED, CANCELLED)


@dataclass(frozen=True)
class Lease:
    job_id: str
    attempt: int
    worker_id: str


@dataclass
class Job:
    id: str
    payload: object = None
    state: str = QUEUED
    attempt: int = 0               # number of the latest attempt
    worker_id: str | None = None   # None unless running
    progress: int = 0
    result: object = None
    error: str | None = None
    deadline: float | None = None  # None unless running
    log: list = field(default_factory=list)
    units: int = 0


@dataclass(frozen=True)
class JobView:
    id: str
    state: str
    attempt: int
    worker_id: str | None
    progress: int
    result: object
    error: str | None
    deadline: float | None
    log: tuple
    units: int
