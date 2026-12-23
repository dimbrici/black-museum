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
        self._callbacks_closed = False  # True once every callback has been called
        self._resolved = False  # set by the first resolution; later ones are ignored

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

        If every callback was already called, ``fn`` is called immediately in the calling
        thread; otherwise it joins the queue of callbacks and is called, in order, by the
        thread that resolves the handle.
        """
        with self._lock:
            if not self._callbacks_closed:
                self._callbacks.append(fn)
                return
        try:
            fn(self)
        except BaseException:  # README: any exception from a callback is ignored
            pass

    # -- resolution (used by the pool) ---------------------------------------

    def _set_result(self, value):
        return self._resolve(value, None)

    def _set_exception(self, error):
        return self._resolve(None, error)

    def _resolve(self, value, error):
        with self._lock:
            if self._resolved:
                return 0
            self._resolved = True
            self._value = value
            self._error = error
        return self._finish()

    def _finish(self):
        """Mark done, run all callbacks in order; return how many of them raised."""
        self._event.set()
        errors = 0
        while True:
            with self._lock:
                if not self._callbacks:
                    self._callbacks_closed = True
                    return errors
                fn = self._callbacks.pop(0)
            try:
                fn(self)
            except BaseException:
                errors += 1
