"""Plain data objects.

In a change request's ``files`` mapping the value is the full proposed text of
the file, or ``None`` when the change deletes the file. ``base`` holds, for the
same paths, what the target branch contained when the change was started or
last rebased (``None`` when the file did not exist).
"""
import hashlib
import json
from dataclasses import dataclass, field

APPROVE = "approve"
REQUEST_CHANGES = "request_changes"

OPEN = "open"
MERGED = "merged"
CLOSED = "closed"


def content_id(files):
    """Digest of a ``{path: text-or-None}`` mapping."""
    blob = json.dumps(sorted(files.items()))
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class Review:
    """One reviewer's verdict."""
    user: str
    verdict: str
    content_id: str
    at: float
    comment: str = ""


@dataclass
class Suggestion:
    """A reviewer's proposed replacement of one piece of text in one file."""
    id: int
    user: str
    path: str
    old: str
    new: str
    applied: bool = False


@dataclass
class ChangeRequest:
    id: int
    author: str
    title: str
    files: dict
    base: dict
    description: str = ""
    state: str = OPEN
    revision: int = 1
    reviews: list = field(default_factory=list)
    suggestions: list = field(default_factory=list)
    auto_merge_by: str | None = None
    auto_merge_content: str | None = None
    contributors: set = field(default_factory=set)
    history: list = field(default_factory=list)


@dataclass
class Status:
    """What a user sees about a change request.

    ``approvals``: users whose approval currently counts, sorted.
    ``blocking``: users whose "changes requested" currently blocks, sorted.
    ``missing``: human-readable requirements that are not yet met.
    ``mergeable``: true when the change is open and nothing is missing.
    """
    state: str
    content_id: str
    approvals: list
    blocking: list
    missing: list
    mergeable: bool
    auto_merge: bool
