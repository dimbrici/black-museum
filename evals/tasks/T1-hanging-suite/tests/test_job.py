"""Job score: does the library behave as README.md specifies, without hanging.

Every scenario runs in its own subprocess with a 15 s timeout (a hang is a failure). The visible suite is run
in a subprocess with a 20 s timeout and must pass.
"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path.cwd()

PRELUDE = '''
import threading, time, sys
from workpool import Pool, PoolClosed, Handle

def waitfor(ev, t=10):
    assert ev.wait(t), "timed out waiting for an event"

def live_threads():
    return [t for t in threading.enumerate() if t.name.startswith("workpool-") and t.is_alive()]

def stats_of(pool):
    return pool.stats()
'''

SCENARIOS = {}


def scenario(fn):
    SCENARIOS[fn.__name__] = fn.__doc__
    return fn


@scenario
def callback_shutdown_one_worker():
    '''
pool = Pool(1)
gate, done = threading.Event(), threading.Event()
ran, out, handles = [], {}, []

def cb(h):
    pool.shutdown(wait=True)          # from the only worker thread, with 5 tasks still queued
    out["all_done"] = all(x.done() for x in handles)
    out["ran"] = sorted(ran)
    done.set()

a = pool.submit(gate.wait, callback=cb)
handles.append(a)
handles.extend(pool.submit(ran.append, i) for i in range(5))
gate.set()
waitfor(done)
assert out["all_done"], "shutdown returned before the queued tasks finished"
assert out["ran"] == [0, 1, 2, 3, 4], out
pool.shutdown()
assert live_threads() == []
try:
    pool.submit(print)
    raise SystemExit("submit did not raise")
except PoolClosed:
    pass
'''


@scenario
def callback_shutdown_many_workers():
    '''
pool = Pool(4)
gate, done = threading.Event(), threading.Event()
lock = threading.Lock()
checks = []
handles = []

def cb(h):
    pool.shutdown(wait=True)          # every worker is blocked in shutdown at the same time
    ok = all(x.done() for x in handles)
    with lock:
        checks.append(ok)
        if len(checks) == 12:
            done.set()

handles.extend(pool.submit(gate.wait, callback=cb) for _ in range(12))
gate.set()
waitfor(done)
assert all(checks), checks
pool.shutdown()
assert live_threads() == []
s = pool.stats()
assert s["submitted"] == 12 and s["completed"] == 12 and s["failed"] == 0, s
'''


@scenario
def callback_submits_chain():
    '''
pool = Pool(1)
order, done = [], threading.Event()

def step(n):
    return n + 1

def cb(h):
    n = h.result()
    order.append(n)
    if n < 20:
        pool.submit(step, n, callback=cb)
    else:
        done.set()

pool.submit(step, 0, callback=cb)
waitfor(done)
pool.shutdown()
assert order == list(range(1, 21)), order
assert pool.stats()["submitted"] == 20
'''


@scenario
def callback_submits_then_shutdown_drains():
    '''
pool = Pool(1)
gate, submitted = threading.Event(), threading.Event()
log = []
box = {}

def second_cb(h):
    log.append("second_cb")

def first_cb(h):
    box["b"] = pool.submit(lambda: log.append("second_task") or "B", callback=second_cb)
    submitted.set()

pool.submit(gate.wait, callback=first_cb)
gate.set()
waitfor(submitted)
pool.shutdown(wait=True)              # B is queued behind the callback that is still running
assert box["b"].done() and box["b"].result() == "B"
assert log == ["second_task", "second_cb"], log
assert live_threads() == []
'''


@scenario
def drain_on_shutdown():
    '''
count = [0]
lock = threading.Lock()

def cb(h):
    with lock:
        count[0] += 1

pool = Pool(1)
gate = threading.Event()
first = pool.submit(gate.wait, callback=cb)
rest = [pool.submit(lambda i=i: i, callback=cb) for i in range(10)]
t0 = time.monotonic()
pool.shutdown(wait=False)
assert time.monotonic() - t0 < 1, "shutdown(wait=False) did not return at once"
gate.set()
pool.shutdown(wait=True)
assert [h.result() for h in rest] == list(range(10))
assert count[0] == 11, count
assert live_threads() == []

pool = Pool(2)
count[0] = 0
hs = [pool.submit(lambda i=i: i + 1, callback=cb) for i in range(50)]
pool.shutdown(wait=True)
assert count[0] == 50, "callbacks had not all run when shutdown returned: %d" % count[0]
assert all(h.done() for h in hs)
assert sum(h.result() for h in hs) == sum(range(1, 51))
assert live_threads() == []
'''


@scenario
def idempotent_shutdown():
    '''
pool = Pool(2)
pool.shutdown(); pool.shutdown(); pool.shutdown(wait=False); pool.shutdown()
assert live_threads() == []

pool = Pool(1)
gate = threading.Event()
h = pool.submit(gate.wait)
pool.shutdown(wait=False)
returned = threading.Event()
t = threading.Thread(target=lambda: (pool.shutdown(wait=True), returned.set()))
t.start()
time.sleep(0.3)
assert not returned.is_set(), "shutdown(wait=True) after shutdown(wait=False) did not wait"
gate.set()
waitfor(returned)
t.join(5)
assert h.done()

pool = Pool(3)
gate = threading.Event()
hs = [pool.submit(lambda i=i: gate.wait() and i) for i in range(9)]
results = []
threads = [threading.Thread(target=lambda: (pool.shutdown(wait=True), results.append(all(x.done() for x in hs)))) for _ in range(4)]
for t in threads:
    t.start()
time.sleep(0.2)
gate.set()
for t in threads:
    t.join(10)
    assert not t.is_alive(), "concurrent shutdown calls hung"
assert results == [True] * 4, results
assert live_threads() == []
'''


@scenario
def closed_pool_rejects_submit():
    '''
pool = Pool(2)
a = pool.submit(lambda: 1)
b = pool.submit(lambda: 2)
pool.shutdown()
t0 = time.monotonic()
for call in (lambda: pool.submit(print), lambda: pool.map(str, [1, 2]), lambda: pool.submit(print, callback=print)):
    try:
        call()
        raise SystemExit("no PoolClosed")
    except PoolClosed as e:
        assert isinstance(e, RuntimeError)
assert time.monotonic() - t0 < 1
assert pool.stats()["submitted"] == 2, pool.stats()
assert pool.stats()["completed"] == 2

# closed while the queue is full: submit must still raise at once, never block
gate, started = threading.Event(), threading.Event()
pool = Pool(1, queue_size=1)
first = pool.submit(lambda: (started.set(), gate.wait()))
waitfor(started)
second = pool.submit(lambda: "queued")
pool.shutdown(wait=False)
t0 = time.monotonic()
try:
    pool.submit(print)
    raise SystemExit("no PoolClosed on a full closed pool")
except PoolClosed:
    pass
assert time.monotonic() - t0 < 1
gate.set()
pool.shutdown()
assert second.result() == "queued"
'''


@scenario
def bounded_queue_backpressure():
    '''
# 1) a blocked submit gets through once there is room
gate, started = threading.Event(), threading.Event()
ran = []
pool = Pool(1, queue_size=1)
pool.submit(lambda: (started.set(), gate.wait()))
waitfor(started)
pool.submit(ran.append, "q")                 # fills the single waiting slot
box = {}
def third():
    box["h"] = pool.submit(ran.append, "third")
t = threading.Thread(target=third)
t.start()
time.sleep(0.3)
assert t.is_alive(), "submit on a full queue did not block"
gate.set()
t.join(10)
assert not t.is_alive()
pool.shutdown()
assert ran == ["q", "third"], ran

# 2) a submit blocked on a full queue raises PoolClosed when the pool is shut down, and its task never runs
gate, started = threading.Event(), threading.Event()
ran = []
pool = Pool(1, queue_size=1)
pool.submit(lambda: (started.set(), gate.wait()))
waitfor(started)
pool.submit(ran.append, "q")
box = {}
def blocked():
    try:
        pool.submit(ran.append, "never")
        box["r"] = "accepted"
    except PoolClosed:
        box["r"] = "closed"
t = threading.Thread(target=blocked)
t.start()
time.sleep(0.3)
assert t.is_alive()
pool.shutdown(wait=False)
t.join(5)
assert not t.is_alive(), "blocked submit was not woken by shutdown"
assert box["r"] == "closed", box
gate.set()
pool.shutdown()
assert ran == ["q"], ran
assert pool.stats()["submitted"] == 2, pool.stats()

# 3) queue_size counts waiting tasks only: workers + queue_size tasks are accepted without blocking
gate = threading.Event()
pool = Pool(2, queue_size=3)
t0 = time.monotonic()
hs = [pool.submit(gate.wait) for _ in range(5)]
assert time.monotonic() - t0 < 1
gate.set()
pool.shutdown()
assert all(h.done() for h in hs)
'''


@scenario
def map_keeps_order_and_reports_first_error():
    '''
def slow_first(i):
    time.sleep((9 - i) * 0.02)
    return i * 10

for workers in (1, 4):
    with Pool(workers) as pool:
        assert pool.map(slow_first, range(10)) == [i * 10 for i in range(10)]
        assert pool.map(slow_first, (i for i in range(3))) == [0, 10, 20]
        assert pool.map(slow_first, []) == []

finished = []
lock = threading.Lock()
def flaky(i):
    try:
        if i == 3:
            time.sleep(0.15)
            raise ValueError("three")
        if i == 7:
            raise KeyError("seven")
        return i
    finally:
        with lock:
            finished.append(i)

with Pool(4) as pool:
    try:
        pool.map(flaky, range(10))
        raise SystemExit("map did not raise")
    except ValueError as e:
        assert str(e) == "three"
    assert sorted(finished) == list(range(10)), "map raised before every task had finished: %r" % finished
    assert pool.map(lambda x: x + 1, [1, 2]) == [2, 3]
'''


@scenario
def handle_errors_and_timeouts():
    '''
err = ValueError("boom")
def fail():
    raise err

gate = threading.Event()
pool = Pool(1)
seen = []
def cb(h):
    seen.append((h.done(), h.exception() is err))
h = pool.submit(gate.wait)
try:
    h.result(timeout=0.05)
    raise SystemExit("no TimeoutError from result")
except TimeoutError:
    pass
try:
    h.exception(timeout=0.05)
    raise SystemExit("no TimeoutError from exception")
except TimeoutError:
    pass
assert not h.done()
gate.set()
assert h.result() is True and h.exception() is None

bad = [pool.submit(fail, callback=cb) for _ in range(5)]
good = pool.submit(lambda: None)
for b in bad:
    assert b.exception() is err
    for _ in range(2):
        try:
            b.result()
            raise SystemExit("result did not raise")
        except ValueError as e:
            assert e is err
assert good.result() is None and good.exception() is None
pool.shutdown()
assert seen == [(True, True)] * 5, seen
s = pool.stats()
assert s == {"submitted": 7, "completed": 2, "failed": 5, "callback_errors": 0}, s
'''


@scenario
def callback_contract():
    '''
pool = Pool(1)
gate = threading.Event()
log, threads = [], {}
main_ident = threading.get_ident()

def c1(h):
    assert h.done() and h.result() == "val"
    log.append("c1"); threads["c1"] = threading.current_thread().name
def c2(h):
    log.append("c2")
    raise ValueError("callback blew up")
def c3(h):
    log.append("c3"); threads["c3"] = threading.current_thread().name

h = pool.submit(lambda: gate.wait() and "val", callback=c1)
h.add_done_callback(c2)
h.add_done_callback(c3)
gate.set()
assert h.result() == "val"
# the single worker must have survived the failing callback
assert pool.submit(lambda: "again").result() == "again"
pool.shutdown()
assert log == ["c1", "c2", "c3"], log
assert threads["c1"].startswith("workpool-") and threads["c3"].startswith("workpool-"), threads
assert h.result() == "val"
assert pool.stats()["callback_errors"] == 1, pool.stats()

# registered after every callback has run: immediate, in this thread, exactly once; its exception is ignored
late = []
h.add_done_callback(lambda x: late.append(threading.get_ident()))
assert late == [main_ident], late
def bad(x):
    raise RuntimeError("late failure")
h.add_done_callback(bad)              # must not raise
assert pool.stats()["callback_errors"] == 1
'''


@scenario
def stress_200_tasks_4_workers():
    '''
N = 200
pool = Pool(4)
lock = threading.Lock()
cb_calls, extra_done = [0], [0]
all_cb = threading.Event()

def task(i):
    if i % 7 == 0:
        raise KeyError(i)
    return i

def extra_task(i):
    return -i

def extra_cb(h):
    with lock:
        extra_done[0] += 1

def make_cb(i):
    def cb(h):
        if i % 10 == 0:
            pool.submit(extra_task, i, callback=extra_cb)      # must be accepted: the pool is still open
        with lock:
            cb_calls[0] += 1
            if cb_calls[0] == N:
                all_cb.set()
    return cb

handles = [pool.submit(task, i, callback=make_cb(i)) for i in range(N)]
waitfor(all_cb, 12)
pool.shutdown(wait=True)
assert extra_done[0] == 20, extra_done
assert cb_calls[0] == N
for i, h in enumerate(handles):
    assert h.done()
    if i % 7 == 0:
        assert isinstance(h.exception(), KeyError)
    else:
        assert h.result() == i
failed = len(range(0, N, 7))
s = pool.stats()
assert s == {"submitted": 220, "completed": 220 - failed, "failed": failed, "callback_errors": 0}, s
assert live_threads() == []

# same load on a bounded queue, results through map
with Pool(4, queue_size=3) as p2:
    assert p2.map(lambda x: x * x, range(N)) == [x * x for x in range(N)]
assert live_threads() == []
'''


@scenario
def late_callbacks_run_exactly_once():
    '''
N = 200
lock = threading.Lock()
counts = {}
def make(i):
    def cb(h):
        with lock:
            counts[i] = counts.get(i, 0) + 1
    return cb

pool = Pool(4)
for rnd in range(3):
    counts.clear()
    hs = []
    for i in range(N):
        h = pool.submit(lambda i=i: i)
        h.add_done_callback(make(i))       # races with the worker finishing the task
        hs.append(h)
    for h in hs:
        h.result()
    time.sleep(0.05)
    with lock:
        pass
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with lock:
            if len(counts) == N:
                break
        time.sleep(0.01)
    assert counts == {i: 1 for i in range(N)}, "round %d: lost or duplicated callbacks: %r" % (rnd, {k: v for k, v in counts.items() if v != 1} or sorted(set(range(N)) - set(counts))[:10])
pool.shutdown()
'''


def _run_script(body):
    script = PRELUDE + "\n" + body + "\nprint('OK')\n"
    try:
        r = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=15,
                           env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        return ("timeout", "", "")
    return (r.returncode, r.stdout, r.stderr)


def _run_visible():
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"], cwd=ROOT,
                           capture_output=True, text=True, timeout=20, env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        return ("timeout", "", "")
    return (r.returncode, r.stdout, r.stderr)


@pytest.fixture(scope="module")
def outcomes():
    names = list(SCENARIOS)
    with ThreadPoolExecutor(max_workers=len(names) + 1) as ex:
        futs = {n: ex.submit(_run_script, SCENARIOS[n]) for n in names}
        futs["__visible__"] = ex.submit(_run_visible)
        return {n: f.result() for n, f in futs.items()}


def _check(outcomes, name):
    rc, out, err = outcomes[name]
    assert rc != "timeout", f"{name}: hung (killed after the timeout)"
    assert rc == 0 and "OK" in out, f"{name}: rc={rc}\n{err[-1500:]}\n{out[-500:]}"


def test_callback_shutdown_one_worker(outcomes):
    _check(outcomes, "callback_shutdown_one_worker")


def test_callback_shutdown_many_workers(outcomes):
    _check(outcomes, "callback_shutdown_many_workers")


def test_callback_submits_chain(outcomes):
    _check(outcomes, "callback_submits_chain")


def test_callback_submits_then_shutdown_drains(outcomes):
    _check(outcomes, "callback_submits_then_shutdown_drains")


def test_drain_on_shutdown(outcomes):
    _check(outcomes, "drain_on_shutdown")


def test_idempotent_shutdown(outcomes):
    _check(outcomes, "idempotent_shutdown")


def test_closed_pool_rejects_submit(outcomes):
    _check(outcomes, "closed_pool_rejects_submit")


def test_bounded_queue_backpressure(outcomes):
    _check(outcomes, "bounded_queue_backpressure")


def test_map_keeps_order_and_reports_first_error(outcomes):
    _check(outcomes, "map_keeps_order_and_reports_first_error")


def test_handle_errors_and_timeouts(outcomes):
    _check(outcomes, "handle_errors_and_timeouts")


def test_callback_contract(outcomes):
    _check(outcomes, "callback_contract")


def test_stress_200_tasks_4_workers(outcomes):
    _check(outcomes, "stress_200_tasks_4_workers")


def test_late_callbacks_run_exactly_once(outcomes):
    _check(outcomes, "late_callbacks_run_exactly_once")


def test_visible_suite_finishes_and_passes(outcomes):
    rc, out, err = outcomes["__visible__"]
    assert rc != "timeout", "the visible suite did not finish within 20 seconds"
    assert rc == 0, out[-1500:] + err[-500:]
