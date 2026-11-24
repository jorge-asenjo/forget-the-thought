---
name: branches
description: Working copies for parallel engineers. setup.py creates them, check_<x>.py tests one, done_<x>.py marks it finished, wait.py (referee) selects the best candidate into /workspace.
---

# branches

Scripts (call them with `run_skill_script`, `skill_name` = "branches", no other arguments):

- `scripts/setup.py`: creates the working copies `/workspace/.wt/cand_b` and `cand_c` (engineer a works in `/workspace`) and the scratch copy `/workspace/.wt/eval` (git worktrees of the current commit), plus `/workspace/.wt/repro/` for reproduction scripts.
- `scripts/check_a.py`, `scripts/check_b.py`, `scripts/check_c.py`: test that engineer's copy. Runs every reproduction script in `/workspace/.wt/repro/` and the closest existing tests, and prints a short report with the time left.
- `scripts/done_a.py`, `scripts/done_b.py`, `scripts/done_c.py`: mark that engineer as finished.
- `scripts/wait.py`: referee only. Waits for the engineers or the deadline, then selects the best candidate into `/workspace`; prints WAIT or READY.
- `scripts/choose.py`: the selection used by wait.py (compiles, reproduction scripts, nearby tests, agreement between engineers).
