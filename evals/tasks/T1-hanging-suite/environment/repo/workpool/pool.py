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
        self._running = 0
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
        Blocks while the queue is full.
        """
        task = _Task(fn, args, kwargs)
        if callback is not None:
            task.handle.add_done_callback(callback)
        with self._cv:
            self._stats["submitted"] += 1
            while self._max_queue and len(self._queue) >= self._max_queue:
                self._cv.wait()
            if self._closed:
                raise PoolClosed("pool is shut down")
            self._queue.append(task)
            self._cv.notify_all()
        return task.handle

    def map(self, fn, iterable):
        """Apply ``fn`` to every item and return the results as a list."""
        import queue as _queue

        finished = _queue.Queue()
        count = 0
        for item in iterable:
            self.submit(fn, item, callback=finished.put)
            count += 1
        return [finished.get().result() for _ in range(count)]

    def stats(self):
        """Return a snapshot of the pool counters as a dict."""
        with self._cv:
            return dict(self._stats)

    def shutdown(self, wait=True):
        """Stop accepting tasks; with ``wait`` block until the pool is idle."""
        with self._cv:
            self._closed = True
            self._cv.notify_all()
            if not wait:
                return
            while self._queue or self._running:
                self._cv.wait()
        for t in self._threads:
            if t is not threading.current_thread():
                t.join()

    # -- worker ---------------------------------------------------------------

    def _worker(self):
        while True:
            with self._cv:
                if self._closed:
                    return
                while not self._queue:
                    self._cv.wait()
                    if self._closed:
                        return
                task = self._queue.popleft()
                self._running += 1
                self._cv.notify_all()
            try:
                self._run(task)
            finally:
                with self._cv:
                    self._running -= 1
                    self._cv.notify_all()

    def _run(self, task):
        try:
            value = task.fn(*task.args, **task.kwargs)
        except Exception as exc:
            with self._cv:
                self._stats["failed"] += 1
            task.handle._set_exception(exc)
        else:
            with self._cv:
                self._stats["completed"] += 1
            task.handle._set_result(value)
