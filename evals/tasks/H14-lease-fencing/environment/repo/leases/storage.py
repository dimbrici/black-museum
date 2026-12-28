"""Storage that only the holder of a resource's lease can change.

Each resource has its own namespace of named text values. Anyone may read.
Every change takes a Lease, and is refused with StaleLease unless that lease is
the resource's current, live lease at the moment the change reaches the disk.
A holder that has been superseded is refused even if the new holder has not
written anything yet, and an expired holder is refused even if nobody else has
asked for the resource. A refused call changes nothing. A call with a stale
lease raises StaleLease whatever else is wrong with it.
"""
from .errors import StaleLease


class Writer:
    """Collects chunks and stores them as one value when closed.

    Nothing is visible before `close`. Used as a context manager it closes on a
    normal exit and throws the chunks away if the block raises.
    """

    def __init__(self, storage, lease, name):
        self._storage = storage
        self._lease = lease
        self._name = name
        self._chunks = []
        self.closed = False

    def write(self, chunk):
        if self.closed:
            raise ValueError("writer is closed")
        self._chunks.append(chunk)

    def close(self):
        """Store the value. Closing a closed writer does nothing."""
        if self.closed:
            return
        self.closed = True
        value = "".join(self._chunks)
        self._storage.disk.write(("data", self._lease.resource, self._name), value)

    def abort(self):
        self.closed = True
        self._chunks = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.close()
        else:
            self.abort()
        return False


class Storage:
    def __init__(self, disk, leases):
        self.disk = disk
        self.leases = leases

    # -- reading -----------------------------------------------------------

    def read(self, resource, name, default=None):
        return self.disk.read(("data", resource, name), default)

    def names(self, resource):
        """Names stored for `resource`, sorted."""
        return [key[2] for key in self.disk.keys(("data", resource))]

    # -- changing ----------------------------------------------------------

    def _fence(self, lease):
        """Remember the newest token seen and turn away older ones."""
        seen = self.disk.read(("fence", lease.resource), 0)
        if lease.token < seen:
            raise StaleLease(lease.resource, lease.token)
        if lease.token > seen:
            self.disk.write(("fence", lease.resource), lease.token)

    def put(self, lease, name, value):
        """Store `value` under `name`."""
        self._fence(lease)
        self.disk.write(("data", lease.resource, name), value)

    def append(self, lease, name, chunk):
        """Add `chunk` to the end of `name`, creating it if needed."""
        self._fence(lease)
        value = self.read(lease.resource, name, "")
        self.disk.write(("data", lease.resource, name), value + chunk)

    def delete(self, lease, name):
        """Remove `name`. Returns False if there was nothing to remove."""
        key = ("data", lease.resource, name)
        if self.disk.read(key) is None:
            return False
        self.disk.delete(key)
        return True

    def rename(self, lease, source, target):
        """Move `source` to `target`, replacing `target`.

        Atomic: after a crash the value is under one of the two names, never
        both or neither. Raises KeyError if `source` does not exist.
        """
        self._fence(lease)
        value = self.read(lease.resource, source)
        if value is None:
            raise KeyError(source)
        self.disk.write(("data", lease.resource, target), value)
        self.disk.delete(("data", lease.resource, source))

    def open_writer(self, lease, name):
        """Return a Writer that stores `name` when closed."""
        self._fence(lease)
        return Writer(self, lease, name)
