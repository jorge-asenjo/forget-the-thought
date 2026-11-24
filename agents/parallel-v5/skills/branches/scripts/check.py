"""Test one candidate copy: compile the changed files, run every repro script and the closest tests.

Engineers call check_a.py / check_b.py / check_c.py (no arguments), which call run_check() below.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (cand_dir, changed_files, elapsed, related_tests, repair_escapes, repro_scripts, run,  # noqa: E402
                    run_repro, run_tests, source_diff, tail, workspace)

STOP_AFTER = 255  # seconds after setup: engineers must give their final answer; the referee selects at 270 s


def run_check(cand):
    ws = workspace()
    d = cand_dir(ws, cand)
    if not os.path.isdir(d):
        print("no working copy for candidate %s (expected %s)" % (cand, d))
        return
    diff = source_diff(d)
    files = changed_files(diff)
    print("candidate %s: %d source file(s) changed: %s" % (cand, len(files), ", ".join(files) or "NONE"))
    if not files:
        print("You have not changed any source file in %s yet. Edit the source now." % d)
    else:
        py = [f for f in files if f.endswith(".py") and os.path.exists(os.path.join(d, f))]
        fixed = repair_escapes(d, py)
        if fixed:
            print("repaired literal backslash-n sequences (an edit saved several lines as one) in: %s. "
                  "Re-read those lines before editing them again." % ", ".join(fixed))
        if py:
            rc, out = run([sys.executable, "-m", "py_compile", *py], d, 60)
            print("compile:", "ok" if rc == 0 else "FAILED\n" + tail(out, 600))
        scripts = repro_scripts(ws)
        for script in scripts:
            ok, out = run_repro(script, d)
            print("repro %s: %s" % (os.path.basename(script), "PASS" if ok else "FAIL\n" + tail(out, 500)))
        if not scripts:
            print("repro: none written yet (write /workspace/.wt/repro/%s.py)" % cand)
        tests = related_tests(d, files)
        if tests:
            passed, failed, out = run_tests(tests, d, 90)
            print("nearby tests %s: %d passed, %d failed" % (" ".join(tests), passed, failed))
            if failed:
                print("(a failure is expected when a test asserts the OLD behaviour the issue asks to change; "
                      "do not undo the requested change for it)")
                print(tail(out, 700))
        else:
            print("nearby tests: none found by name")
    t = elapsed(ws)
    if t is not None:
        left = STOP_AFTER - t
        print("elapsed: %.0f s." % t, "STOP NOW: give your final answer without more tool calls." if left <= 0
              else "You have about %.0f s left before you must give your final answer." % left)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--cand", default="a")
    a, _ = ap.parse_known_args()
    run_check(a.cand.strip().strip("\"'").lower()[:1] or "a")
