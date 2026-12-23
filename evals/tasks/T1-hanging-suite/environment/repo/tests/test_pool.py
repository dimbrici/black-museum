import threading

import pytest

from workpool import Pool, PoolClosed


def test_runs_tasks_in_parallel_threads():
    names = set()
    barrier = threading.Barrier(3)

    def work():
        barrier.wait()
        names.add(threading.current_thread().name)

    with Pool(3) as pool:
        for h in [pool.submit(work) for _ in range(3)]:
            h.result()
    assert len(names) == 3


def test_invalid_arguments():
    with pytest.raises(ValueError):
        Pool(0)
    with pytest.raises(ValueError):
        Pool(2, queue_size=-1)


def test_map_with_one_worker():
    with Pool(1) as pool:
        assert pool.map(lambda x: x * 2, range(5)) == [0, 2, 4, 6, 8]


def test_submit_after_shutdown_raises():
    pool = Pool(2)
    pool.shutdown()
    with pytest.raises(PoolClosed):
        pool.submit(print)


def test_submit_after_shutdown_raises_even_with_full_queue():
    gate = threading.Event()
    pool = Pool(1, queue_size=1)
    first = pool.submit(gate.wait)
    second = pool.submit(lambda: "queued")
    pool.shutdown(wait=False)
    with pytest.raises(PoolClosed):
        pool.submit(lambda: "late")
    gate.set()
    assert first.result() is True
    assert second.result() == "queued"
    pool.shutdown()


def test_shutdown_runs_everything_that_was_queued():
    pool = Pool(1)
    handles = [pool.submit(lambda i=i: i * i) for i in range(20)]
    pool.shutdown(wait=True)
    assert [h.result() for h in handles] == [i * i for i in range(20)]


def test_shutdown_twice():
    pool = Pool(2)
    pool.submit(lambda: 1).result()
    pool.shutdown()
    pool.shutdown()


def test_callback_can_shut_the_pool_down():
    finished = threading.Event()
    pool = Pool(2)

    def cb(handle):
        pool.shutdown(wait=True)
        finished.set()

    h = pool.submit(lambda: "x", callback=cb)
    assert finished.wait(5)
    assert h.result() == "x"


def test_callback_can_submit_more_work():
    pool = Pool(2)
    results = []
    done = threading.Event()

    def step(n):
        return n + 1

    def cb(handle):
        n = handle.result()
        results.append(n)
        if n < 5:
            pool.submit(step, n, callback=cb)
        else:
            done.set()

    pool.submit(step, 0, callback=cb)
    assert done.wait(5)
    pool.shutdown()
    assert results == [1, 2, 3, 4, 5]
