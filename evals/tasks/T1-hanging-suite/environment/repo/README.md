# workpool

A small thread pool with future-like handles. Standard library only.

```python
from workpool import Pool, PoolClosed

with Pool(workers=4, queue_size=16) as pool:
    h = pool.submit(pow, 2, 10, callback=lambda handle: print(handle.result()))
    print(h.result())                      # 1024
    print(pool.map(str.upper, ["a", "b"]))  # ['A', 'B']
```

## Behaviour (this is the specification)

### Pool

1. `Pool(workers=4, queue_size=0)` starts `workers` daemon threads named `workpool-0`, `workpool-1`, ... immediately.
   `workers < 1` or `queue_size < 0` raise `ValueError`. `queue_size` is the maximum number of tasks that may be
   *waiting* (accepted but not yet started); `0` means unbounded. Tasks already running do not count.
2. `submit(fn, /, *args, callback=None, **kwargs)` queues `fn(*args, **kwargs)` and returns a `Handle`.
   `callback`, if given, is registered on the handle before the task can start (it is the first callback).
   - If the queue is full, `submit` blocks until there is room.
   - After `shutdown()` has been called (even `shutdown(wait=False)`, even if that call has not returned yet),
     `submit` raises `PoolClosed` immediately, from any thread, without blocking and without queueing anything.
     A `submit` that is blocked on a full queue when `shutdown()` is called also raises `PoolClosed`; its task never runs.
3. `map(fn, iterable)` submits `fn(item)` for each item and returns the list of results **in input order**,
   whatever order the tasks finish in. It waits for every task. If any task raised, `map` raises the exception of
   the first failing item in input order, but only after all tasks have finished. An empty iterable gives `[]`.
   `map` uses `submit`, so it raises `PoolClosed` on a closed pool.
4. `PoolClosed` is a subclass of `RuntimeError`.
5. `stats()` returns a new dict with these counters: `submitted` (tasks accepted by `submit`; calls that raised
   `PoolClosed` are not counted), `completed` (tasks that returned normally), `failed` (tasks that raised) and
   `callback_errors` (exceptions raised by callbacks run by pool threads, see Handle). They are updated when the
   event happens, so after `shutdown(wait=True)` returns, `completed + failed == submitted`.
6. Used as a context manager the pool calls `shutdown(wait=True)` on exit.

### Handle

1. `done()` is true once the task has finished, whether it returned or raised.
2. `result(timeout=None)` returns the task's return value. If the task raised, `result()` re-raises that very
   exception object (every time it is called). If `timeout` seconds pass first it raises `TimeoutError`.
3. `exception(timeout=None)` returns the exception the task raised, or `None` if it returned; `TimeoutError` as above.
4. Exceptions raised by tasks are stored in the handle. They are never lost and never take down a worker thread.
5. A handle is resolved exactly once: a later attempt to resolve it again, with a value or an exception, is
   ignored. The first outcome stays and no callback is called a second time.
6. `add_done_callback(fn)` arranges for `fn(handle)` to be called once the handle is done.
   - Every callback is called exactly once, in the order the callbacks were registered.
   - A callback registered while the task is unfinished runs in the pool thread that ran the task, right after the
     handle is resolved and before that thread takes another task.
   - A callback registered on a handle whose callbacks have all been called already runs immediately in the
     registering thread. (Registered between "done" and the end of that run, it is simply called last, by the
     thread that is running the callbacks.)
   - A callback that raises `Exception` is ignored: later callbacks still run, the handle keeps its result,
     and the worker keeps working. For callbacks run by a pool thread, `stats()["callback_errors"]` counts it.
   - A callback that raises a `BaseException` which is not an `Exception` (for example `SystemExit`) is treated
     exactly the same way: it is ignored and counted, later callbacks still run, callbacks registered afterwards
     still run, and the worker keeps working.
   - `done()` is already true and `result()` already works inside a callback.

### Shutdown

`shutdown(wait=True)` can be called any number of times, from any thread, including concurrently, and from inside
tasks and callbacks running in the pool.

1. The first call closes the pool (see `submit`). Queued tasks are **not** discarded: every task that was accepted
   still runs, and its callbacks run.
2. `shutdown(wait=False)` returns immediately.
3. `shutdown(wait=True)` returns only after every accepted task has finished and all of their callbacks have run.
   Called from a thread that is not one of the pool's threads, it also waits until all the pool's threads have
   exited, so no `workpool-*` thread is alive when it returns.
4. Called from one of the pool's own threads (a task or a callback), `shutdown(wait=True)` cannot wait for the
   calling thread itself, nor for another pool thread that is itself blocked inside `shutdown(wait=True)`. It waits
   for everything else (queued tasks, other running tasks and their callbacks) and then returns. It does not join threads.
   Because the calling thread may be the only one free to run the queued tasks (a pool with one worker), it takes
   queued tasks from the queue and runs them itself, callbacks included, while any are waiting; so `shutdown` called
   from a callback never deadlocks, whatever the number of workers.
5. Each call has its own `wait` argument: `shutdown(wait=False)` followed by `shutdown(wait=True)` does wait.
   Repeating `shutdown` on a pool that is already shut down and idle returns at once.
6. Tasks and callbacks may call `submit` while the pool is open (for example a callback that queues follow-up work).
   Work accepted before `shutdown` was called is still completed by `shutdown(wait=True)`.
