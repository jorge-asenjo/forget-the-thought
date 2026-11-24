"""Referee: wait until the three engineers are done or the deadline passes, then put the best candidate in /workspace.

Prints WAIT (call again) or READY (the best candidate is in /workspace: submit now). Each call waits at most
MAX_WAIT seconds so that it stays well under the sandbox command timeout.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CANDS, done_path, elapsed, workspace  # noqa: E402
from choose import choose  # noqa: E402

DEADLINE = 270  # seconds after setup: then the selection runs whatever the engineers are doing
MAX_WAIT = 150

ws = workspace()
start = time.time()
ready_flag = os.path.join(ws, ".wt", "chosen.txt")
while True:
    if os.path.exists(ready_flag):  # already selected in a previous call
        print("READY: the best candidate is in /workspace. Call submit_patch now.")
        print(open(ready_flag).read())
        break
    done = [c for c in CANDS if os.path.exists(done_path(ws, c))]
    t = elapsed(ws)
    if len(done) == len(CANDS) or (t is not None and t >= DEADLINE) or t is None:
        report = choose()
        with open(ready_flag, "w") as f:
            f.write(report)
        print("READY: the best candidate is in /workspace. Call submit_patch now.")
        print("engineers done: %s | elapsed %.0f s" % (",".join(done) or "-", t or 0))
        print(report)
        break
    if time.time() - start >= MAX_WAIT:
        print("WAIT: engineers done: %s, elapsed %.0f s. Call scripts/wait.py again." % (",".join(done) or "-", t))
        break
    time.sleep(3)
