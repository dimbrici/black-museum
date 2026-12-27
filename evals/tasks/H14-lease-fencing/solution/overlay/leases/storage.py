"""Storage that only the holder of a resource's lease can change.

Each resource has its own namespace of named text values. Anyone may read.
Every change takes a Lease, and is refused with StaleLease unless that lease is
the resource's current, live lease at the moment the change reaches the disk.
A holder that has been superseded is refused even if the new holder has not
written anything yet, and an expired holder is refused even if nobody else has
asked for the resource. A refused call changes nothing. A call with a stale
lease raises StaleLease whatever else is wrong with it.
"""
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
        self._storage.put(self._lease, self._name, "".join(self._chunks))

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

    def _commit(self, lease, ops):
        """Apply `ops` only if `lease` is good at the moment they land."""
        self.leases.require(lease)
        self.disk.commit(ops, guard=lambda: self.leases.require(lease))

    def put(self, lease, name, value):
        """Store `value` under `name`."""
        self._commit(lease, [("put", ("data", lease.resource, name), value)])

    def append(self, lease, name, chunk):
        """Add `chunk` to the end of `name`, creating it if needed."""
        self.put(lease, name, self.read(lease.resource, name, "") + chunk)

    def delete(self, lease, name):
        """Remove `name`. Returns False if there was nothing to remove."""
        self.leases.require(lease)
        key = ("data", lease.resource, name)
        if self.disk.read(key) is None:
            return False
        self._commit(lease, [("delete", key)])
        return True

    def rename(self, lease, source, target):
        """Move `source` to `target`, replacing `target`, in one commit."""
        self.leases.require(lease)
        value = self.read(lease.resource, source)
        if value is None:
            raise KeyError(source)
        if source == target:
            return
        self._commit(lease, [
            ("put", ("data", lease.resource, target), value),
            ("delete", ("data", lease.resource, source)),
        ])

    def open_writer(self, lease, name):
        """Return a Writer that stores `name` when closed."""
        self.leases.require(lease)
        return Writer(self, lease, name)
