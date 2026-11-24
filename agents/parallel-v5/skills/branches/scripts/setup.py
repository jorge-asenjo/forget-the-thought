"""Create the working copies of engineers b and c (a works in /workspace), the scratch copy used to evaluate candidates, and the folders
for reproduction scripts and done markers. The main tree is not modified."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CANDS, cand_dir, eval_dir, git, workspace  # noqa: E402

ws = workspace()
exclude = os.path.join(ws, ".git", "info", "exclude")
os.makedirs(os.path.dirname(exclude), exist_ok=True)
current = open(exclude).read() if os.path.exists(exclude) else ""
if ".wt/" not in current.split():
    with open(exclude, "a") as f:
        f.write("\n.wt/\n")
for sub in ("repro", "done"):
    os.makedirs(os.path.join(ws, ".wt", sub), exist_ok=True)
stamp = os.path.join(ws, ".wt", "t0")
if not os.path.exists(stamp):
    with open(stamp, "w") as f:
        f.write(str(time.time()))

report = []
for name, d in [(c, cand_dir(ws, c)) for c in CANDS[1:]] + [("eval", eval_dir(ws))]:
    if os.path.isdir(d):
        report.append("%s: already exists" % name)
        continue
    code, out = git(["worktree", "add", "--detach", d, "HEAD"], ws, timeout=120)
    report.append("%s: %s" % (name, "ok" if code == 0 else "FAILED " + out.strip()[-300:]))
print("working copies ready -> a=/workspace, b=/workspace/.wt/cand_b, c=/workspace/.wt/cand_c")
print("; ".join(report))
