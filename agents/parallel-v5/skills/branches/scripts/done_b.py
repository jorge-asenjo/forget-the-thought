"""Mark engineer b as finished (called by its launcher when the engineer returns)."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import done_path, elapsed, workspace  # noqa: E402

ws = workspace()
os.makedirs(os.path.dirname(done_path(ws, "b")), exist_ok=True)
with open(done_path(ws, "b"), "w") as f:
    f.write(str(time.time()))
print("engineer b marked as done at %.0f s" % (elapsed(ws) or 0))
