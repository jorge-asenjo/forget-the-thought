"""Compare the candidates of engineers a, b and c and put the best one in /workspace (called by wait.py).

Candidates are applied and tested one by one in the scratch worktree /workspace/.wt/eval. The main tree holds
engineer a's edit and is only rewritten at the end, if another candidate wins.

Score per candidate (higher is better):
  - does not apply or does not compile: discarded
  - +10 per reproduction script (from any engineer) that passes with this candidate
  - nearby tests: -20 if they cannot even be collected (broken import or syntax) while the unmodified code could;
    otherwise -2 per new failure, at most -6. The penalty is small on purpose: when the issue asks for new behaviour,
    existing tests that encode the old behaviour fail with the correct fix too (the hidden tests update them).
  - +3 per other engineer with the same change, +1 per other engineer touching the same files
Ties: engineer a first (lowest temperature), then the smaller diff.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (CANDS, broken_collection, cand_dir, changed_files, eval_dir, git, norm_diff,  # noqa: E402
                    related_tests, repair_escapes, repro_scripts, run, run_repro, run_tests, source_diff, tail,
                    workspace)

BUDGET = 90  # seconds for the comparison


def _reset(path):
    git(["reset", "-q", "--hard", "HEAD"], path)
    git(["clean", "-q", "-fd"], path)  # in the main tree .wt is excluded, so it survives


def _apply(diff_file, path):
    code, out = git(["apply", "--whitespace=nowarn", diff_file], path)
    return code == 0, out


def _score(ws, cands, diffs, diff_files, t0):
    ev = eval_dir(ws)
    if not os.path.isdir(ev):
        git(["worktree", "add", "--detach", ev, "HEAD"], ws, timeout=120)
    sigs = {c: norm_diff(diffs[c]) for c in cands}
    filesets = {c: tuple(changed_files(diffs[c])) for c in cands}
    repros = repro_scripts(ws)
    tests = []
    for c in cands:
        for t in related_tests(ws, filesets[c]):
            if t not in tests:
                tests.append(t)
    tests = tests[:3]
    _reset(ev)
    base_failed, base_broken = 0, False
    if tests:
        _, base_failed, base_out = run_tests(tests, ev, 40)
        base_broken = broken_collection(base_out)
    scores, notes = {}, {}
    for c in cands:
        same = sum(1 for o in cands if o != c and sigs[o] == sigs[c])
        near = sum(1 for o in cands if o != c and filesets[o] == filesets[c])
        score = 3 * same + 1 * (near - same)
        note = ["agree=%d" % same]
        if time.time() - t0 > BUDGET:
            note.append("not run (time)")
            scores[c], notes[c] = score, note
            continue
        _reset(ev)
        ok, out = _apply(diff_files[c], ev)
        if not ok:
            scores[c], notes[c] = -1000, ["does not apply: " + tail(out, 200)]
            continue
        py = [f for f in filesets[c] if f.endswith(".py") and os.path.exists(os.path.join(ev, f))]
        if py:
            rc, out = run([sys.executable, "-m", "py_compile", *py], ev, 60)
            if rc != 0:
                scores[c], notes[c] = -1000, ["does not compile: " + tail(out, 200)]
                continue
        passed = []
        for r in repros:
            if time.time() - t0 > BUDGET:
                break
            if run_repro(r, ev, 20)[0]:
                passed.append(os.path.basename(r)[:-3])
        score += 10 * len(passed)
        note.append("repro passed=%s/%d" % (",".join(passed) or "-", len(repros)))
        if tests and time.time() - t0 < BUDGET:
            _, failed, out = run_tests(tests, ev, 40)
            if broken_collection(out) and not base_broken:
                score -= 20
                note.append("tests cannot be collected")
            else:
                score -= min(6, 2 * max(0, failed - base_failed))
                note.append("test failures=%d (unmodified=%d)" % (failed, base_failed))
        scores[c], notes[c] = score, note
    return scores, notes


def choose():
    """Apply the best candidate to /workspace. Returns the report as text."""
    t0 = time.time()
    ws = workspace()
    repaired = []
    for c in CANDS:
        d = cand_dir(ws, c)
        if os.path.isdir(d):
            try:
                repaired += ["%s:%s" % (c, f) for f in repair_escapes(d, changed_files(source_diff(d)))]
            except Exception:  # the repair is optional: never block the selection
                pass
    diffs = {c: (source_diff(cand_dir(ws, c)) if os.path.isdir(cand_dir(ws, c)) else "") for c in CANDS}
    diff_dir = os.path.join(ws, ".wt", "diffs")
    os.makedirs(diff_dir, exist_ok=True)
    diff_files = {}
    for c, df in diffs.items():
        diff_files[c] = os.path.join(diff_dir, c + ".patch")
        with open(diff_files[c], "w") as f:
            f.write(df)
    cands = [c for c in CANDS if diffs[c].strip()]
    lines = ["candidates with a source change: %s" % (", ".join(cands) or "none")]
    if repaired:
        lines.append("repaired literal backslash-n edits: %s" % ", ".join(repaired))
    scores, notes, order = {}, {}, list(cands)
    if len(cands) >= 2:
        try:
            scores, notes = _score(ws, cands, diffs, diff_files, t0)
            order = sorted(cands, key=lambda c: (-scores[c], CANDS.index(c), len(diffs[c])))
            order = [c for c in order if scores[c] > -1000] or order  # nothing valid: still submit something
        except Exception as e:  # never leave the task without a patch because of a bug here
            lines.append("scoring failed (%s: %s); falling back to candidate order" % (type(e).__name__, e))
    # Engineer a's edit is already in the main tree: touch it only if another candidate wins.
    chosen = None
    if order and order[0] == "a":
        chosen = "a"
    else:
        _reset(ws)
        for c in order:
            ok, _ = _apply(diff_files[c], ws)
            if ok:
                chosen = c
                break
            _reset(ws)
    for c in CANDS:
        if c in scores:
            lines.append("%s: score %d (%s) files: %s" % (c, scores[c], "; ".join(notes[c]),
                                                          ", ".join(changed_files(diffs[c]))))
        elif not diffs[c].strip():
            lines.append("%s: no source change" % c)
    _, stat = git(["diff", "--stat", "HEAD"], ws)
    lines.append("chosen: %s | %.0f s" % (chosen or "none", time.time() - t0))
    lines.append(tail(stat, 500))
    return "\n".join(lines)


if __name__ == "__main__":
    print(choose())
