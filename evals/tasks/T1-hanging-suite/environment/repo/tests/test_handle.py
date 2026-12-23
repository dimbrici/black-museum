import threading

import pytest

from workpool import Handle, Pool


def test_result_and_done():
    with Pool(2) as pool:
        h = pool.submit(lambda a, b: a + b, 2, 3)
        assert h.result() == 5
        assert h.done()


def test_exception_is_stored_and_reraised():
    boom = ValueError("boom")

    def fail():
        raise boom

    with Pool(1) as pool:
        h = pool.submit(fail)
        assert h.exception() is boom
        with pytest.raises(ValueError):
            h.result()
        with pytest.raises(ValueError):
            h.result()


def test_result_timeout():
    gate = threading.Event()
    with Pool(1) as pool:
        h = pool.submit(gate.wait)
        with pytest.raises(TimeoutError):
            h.result(timeout=0.05)
        gate.set()
        assert h.result() is True


def test_callback_runs_once_with_handle():
    seen = []
    with Pool(1) as pool:
        h = pool.submit(lambda: 7, callback=seen.append)
        h.result()
        pool.shutdown()
    assert seen == [h]


def test_callback_registered_after_done_runs_immediately():
    seen = []
    h = Handle()
    h._set_result(1)
    h.add_done_callback(seen.append)
    assert seen == [h]


def test_callback_exception_does_not_kill_the_worker():
    def bad(handle):
        raise RuntimeError("callback failed")

    with Pool(1) as pool:
        pool.submit(lambda: 1, callback=bad)
        # with a single worker, this only completes if the worker survived the callback error
        assert pool.submit(lambda: 2).result() == 2
