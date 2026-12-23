"""Handle: the future-like object returned by Pool.submit."""
import threading


class Handle:
    """Result holder for one submitted task.

    A handle is resolved exactly once, either with a value or with an exception.
    Completion callbacks are called as ``fn(handle)``.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._value = None
        self._error = None
        self._callbacks = []

    # -- inspection ---------------------------------------------------------

    def done(self):
        """True once the task has finished (successfully or not)."""
        return self._event.is_set()

    def result(self, timeout=None):
        """Return the task's value, or re-raise the exception the task raised.

        Raises TimeoutError if the handle is not done after ``timeout`` seconds.
        """
        if not self._event.wait(timeout):
            raise TimeoutError("task not finished")
        if self._error is not None:
            raise self._error
        return self._value

    def exception(self, timeout=None):
        """Return the exception the task raised, or None if it succeeded."""
        if not self._event.wait(timeout):
            raise TimeoutError("task not finished")
        return self._error

    # -- callbacks ----------------------------------------------------------

    def add_done_callback(self, fn):
        """Call ``fn(handle)`` when the handle is done.

        If the handle is already done, ``fn`` is called immediately in the calling thread.
        """
        if self._event.is_set():
            fn(self)
            return
        self._callbacks.append(fn)

    # -- resolution (used by the pool) ---------------------------------------

    def _set_result(self, value):
        self._value = value
        self._finish()

    def _set_exception(self, error):
        self._error = error
        self._finish()

    def _finish(self):
        self._event.set()
        callbacks = self._callbacks
        self._callbacks = []
        for fn in callbacks:
            fn(self)
