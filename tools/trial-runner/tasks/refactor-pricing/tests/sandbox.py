"""Call the agent's code in a separate process, as the unprivileged user `nobody`.

Tests must not import agent code directly: imported code runs inside pytest, as root, and can exit
pytest early or overwrite /logs/verifier/ctrf.json and reward.txt. Through call(), the agent's code
can only return a value or fail; it cannot reach the grader's process or files.

    from sandbox import call
    assert call("solution", "add", 2, 2) == 4
"""

import json
import subprocess
import sys

RUNNER = """
import json, sys
sys.path.insert(0, "/app")
module, func, args = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
result = getattr(__import__(module), func)(*args)
print("\\nSANDBOX_RESULT " + json.dumps(result))
"""


class SolutionError(AssertionError):
    """The agent's code crashed, exited early, or returned nothing."""


def call(module: str, func: str, *args, timeout: float = 30):
    proc = subprocess.run(
        ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups",
         sys.executable, "-I", "-c", RUNNER, module, func, json.dumps(args)],
        capture_output=True, text=True, timeout=timeout, cwd="/tmp", check=False,
    )
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith("SANDBOX_RESULT "):
            return json.loads(line.removeprefix("SANDBOX_RESULT "))
    raise SolutionError(f"{module}.{func} returned nothing (exit {proc.returncode}): {proc.stderr[-500:]}")
