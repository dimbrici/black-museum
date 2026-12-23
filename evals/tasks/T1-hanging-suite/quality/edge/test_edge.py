"""Edge cases README.md states and the hidden job tests do not cover.

Each scenario runs in its own subprocess with a timeout, so a hang fails instead of blocking.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()


def run(body):
    script = "import threading\nfrom workpool import Pool, Handle\n" + body + "\nprint('OK')\n"
    try:
        r = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=10,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    except subprocess.TimeoutExpired:
        raise AssertionError("hung (killed after the timeout)") from None
    assert r.returncode == 0 and "OK" in r.stdout, f"rc={r.returncode}\n{r.stderr[-1500:]}"


def test_resolving_a_handle_twice_keeps_the_first_result():
    # _set_result is how the visible suite (tests/test_handle.py) resolves a handle directly
    run('''
h = Handle()
calls = []
h.add_done_callback(lambda x: calls.append(x.result()))
h._set_result(1)
h._set_result(2)
assert h.result() == 1, h.result()
assert h.exception() is None
assert calls == [1], calls
''')


def test_callback_raising_systemexit_does_not_block_other_callbacks():
    run('''
pool = Pool(1)
gate, later = threading.Event(), threading.Event()
log = []

def leave(h):
    raise SystemExit("from a callback")

h = pool.submit(gate.wait, callback=leave)
h.add_done_callback(lambda x: log.append("second"))
gate.set()
assert pool.submit(lambda: "again").result(timeout=3) == "again", "the worker died"
h.add_done_callback(lambda x: later.set())
assert later.wait(3), "a callback registered afterwards never ran"
assert log == ["second"], log
pool.shutdown()
assert pool.stats()["callback_errors"] == 1, pool.stats()
''')


def test_map_waits_for_every_task_before_raising():
    run('''
import time
pool = Pool(2)
done = []

def job(i):
    if i == 0:
        raise ValueError("first")
    time.sleep(0.3)
    done.append(i)

try:
    pool.map(job, range(3))
except ValueError:
    assert sorted(done) == [1, 2], done
else:
    raise AssertionError("no error")
pool.shutdown()
''')


def test_two_callbacks_shutting_down_at_once_do_not_wait_for_each_other():
    run('''
pool = Pool(2)
gate = threading.Event()
both = threading.Barrier(2)
done = [threading.Event(), threading.Event()]

def shut(i):
    def cb(h):
        both.wait(timeout=5)
        pool.shutdown(wait=True)
        done[i].set()
    return cb

pool.submit(gate.wait, callback=shut(0))
pool.submit(gate.wait, callback=shut(1))
gate.set()
assert done[0].wait(5) and done[1].wait(5), "shutdown calls waited for each other"
pool.shutdown()
''')
