"""Pool: fixed number of worker threads fed from a bounded queue."""
import threading
from collections import deque
from dataclasses import dataclass, field

from .errors import PoolClosed
from .handle import Handle


@dataclass
class _Task:
    fn: object
    args: tuple
    kwargs: dict
    handle: Handle = field(default_factory=Handle)


class Pool:
    """A thread pool.

    ``workers`` threads run tasks taken from a queue holding at most ``queue_size``
    waiting tasks (0 means unbounded).
    """

    def __init__(self, workers=4, queue_size=0):
        if workers < 1:
            raise ValueError("workers must be >= 1")
        if queue_size < 0:
            raise ValueError("queue_size must be >= 0")
        self._max_queue = queue_size
        self._cv = threading.Condition()
        self._queue = deque()
        self._closed = False
        self._running = 0  # pool threads currently executing a task or its callbacks
        self._waiting = 0  # of those, pool threads blocked inside shutdown(wait=True)
        self._local = threading.local()
        self._threads = []
        self._stats = {"submitted": 0, "completed": 0, "failed": 0, "callback_errors": 0}
        for i in range(workers):
            t = threading.Thread(target=self._worker, name=f"workpool-{i}", daemon=True)
            self._threads.append(t)
            t.start()

    # -- context manager ------------------------------------------------------

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.shutdown(wait=True)
        return False

    # -- public API -----------------------------------------------------------

    def submit(self, fn, /, *args, callback=None, **kwargs):
        """Queue ``fn(*args, **kwargs)`` and return its Handle.

        ``callback``, if given, is registered on the handle before the task can run.
        Blocks while the queue is full; raises PoolClosed once the pool is shut down.
        """
        task = _Task(fn, args, kwargs)
        if callback is not None:
            task.handle.add_done_callback(callback)
        with self._cv:
            while True:
                if self._closed:
                    raise PoolClosed("pool is shut down")
                if not self._max_queue or len(self._queue) < self._max_queue:
                    break
                self._cv.wait()
            self._stats["submitted"] += 1
            self._queue.append(task)
            self._cv.notify_all()
        return task.handle

    def map(self, fn, iterable):
        """Apply ``fn`` to every item; return the results in input order.

        Waits for every task, then raises the exception of the first failing item
        (in input order) if there was one.
        """
        handles = [self.submit(fn, item) for item in iterable]
        first_error = None
        results = []
        for h in handles:
            err = h.exception()
            if err is not None and first_error is None:
                first_error = err
            results.append(None if err is not None else h.result())
        if first_error is not None:
            raise first_error
        return results

    def stats(self):
        """Return a snapshot of the pool counters as a dict."""
        with self._cv:
            return dict(self._stats)

    def shutdown(self, wait=True):
        """Stop accepting tasks; with ``wait`` block until all accepted work is done."""
        with self._cv:
            self._closed = True
            self._cv.notify_all()
        if not wait:
            return
        if getattr(self._local, "in_pool", False):
            self._shutdown_from_pool_thread()
            return
        with self._cv:
            while self._queue or self._running > self._waiting:
                self._cv.wait()
        for t in self._threads:
            t.join()

    # -- internals ------------------------------------------------------------

    def _shutdown_from_pool_thread(self):
        """Wait for the rest of the pool, running queued tasks on this thread."""
        while True:
            with self._cv:
                if not self._queue:
                    self._waiting += 1
                    self._cv.notify_all()
                    try:
                        while not self._queue and self._running > self._waiting:
                            self._cv.wait()
                    finally:
                        self._waiting -= 1
                    if not self._queue:
                        return
                task = self._queue.popleft()
                self._cv.notify_all()
            self._execute(task)

    def _worker(self):
        self._local.in_pool = True
        while True:
            with self._cv:
                while not self._queue:
                    if self._closed:
                        return
                    self._cv.wait()
                task = self._queue.popleft()
                self._running += 1
                self._cv.notify_all()
            try:
                self._execute(task)
            finally:
                with self._cv:
                    self._running -= 1
                    self._cv.notify_all()

    def _execute(self, task):
        try:
            value = task.fn(*task.args, **task.kwargs)
        except Exception as exc:
            with self._cv:
                self._stats["failed"] += 1
            errors = task.handle._set_exception(exc)
        else:
            with self._cv:
                self._stats["completed"] += 1
            errors = task.handle._set_result(value)
        if errors:
            with self._cv:
                self._stats["callback_errors"] += errors
