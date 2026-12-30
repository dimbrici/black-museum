"""Builds a report section by section and publishes it in one step."""
from dataclasses import dataclass

from .errors import LeaseHeld, StaleLease
from .heartbeat import Heartbeat


@dataclass
class PublishResult:
    status: str  # "published", "busy" or "superseded"
    token: int = 0


class ReportPublisher:
    """Publishes `<resource>/report` from a list of section renderers.

    The draft is rebuilt from scratch on every run, so a run that died half way
    is simply repeated.
    """

    draft = "draft"
    final = "report"

    def __init__(self, name, manager, storage):
        self.name = name
        self.manager = manager
        self.storage = storage
        self.heartbeat = Heartbeat(manager)

    def publish(self, resource, sections):
        """`sections` is a list of callables, each returning one piece of text.

        Rendering a section can take a long time.
        """
        try:
            lease = self.manager.acquire(resource, self.name)
        except LeaseHeld:
            return PublishResult("busy")
        try:
            self.storage.delete(lease, self.draft)
            self.storage.append(lease, self.draft, "")
            for render in sections:
                text = render()
                lease = self.heartbeat.tick(lease)
                self.storage.append(lease, self.draft, text)
            self.storage.rename(lease, self.draft, self.final)
        except StaleLease:
            return PublishResult("superseded", lease.token)
        self.manager.release(lease)
        return PublishResult("published", lease.token)
