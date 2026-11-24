"""Shared helpers for the branches skill. Runs inside the task sandbox (cwd is a temporary directory)."""

import os
import re
import subprocess
import sys

CANDS = ("a", "b", "c")
TEST_RE = re.compile(r"(^|/)(tests?|testing)/|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)conftest\.py$")


def workspace():
    """The repository root. In the subprocess sandbox /workspace is a different real path."""
    cands = [os.environ.get("PWD", ""), *os.environ.get("PYTHONPATH", "").split(os.pathsep), "/workspace"]
    for c in cands:
        if c and os.path.isdir(os.path.join(c, ".git")):
            return os.path.abspath(c)
    sys.exit("workspace not found")


def cand_dir(ws, cand):
    """Engineer a works in the main tree (the model naturally uses relative paths there); b and c in worktrees."""
    return ws if cand == "a" else os.path.join(ws, ".wt", "cand_" + cand)


def done_path(ws, cand):
    return os.path.join(ws, ".wt", "done", cand)


def eval_dir(ws):
    """Scratch worktree where candidates are applied and tested (the main tree is never touched while testing)."""
    return os.path.join(ws, ".wt", "eval")


def elapsed(ws):
    """Seconds since setup.py ran (about the start of the task), or None."""
    import time
    try:
        return time.time() - float(open(os.path.join(ws, ".wt", "t0")).read())
    except (OSError, ValueError):
        return None


def run(cmd, cwd, timeout=60, env=None):
    """Run a shell command; return (exit_code, combined output). Exit code 124 means timeout."""
    try:
        r = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True,
                           timeout=timeout, env=env)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        out = e.stdout or ""
        out = out.decode(errors="replace") if isinstance(out, bytes) else out
        return 124, out + "\n[timeout after %ss]" % timeout


def git(args, cwd, timeout=60):
    return run(["git", *args], cwd, timeout)


def source_diff(path):
    """Diff of the copy against HEAD, new files included, test files and the .wt folder excluded."""
    git(["add", "-N", "--", "."], path)
    code, out = git(["diff", "HEAD", "--binary", "--", ".", ":(exclude).wt", ":(exclude)**/.wt"], path)
    if code != 0:
        return ""
    keep, block = [], []
    for line in out.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if block:
                keep.append(block)
            block = [line]
        elif block:
            block.append(line)
    if block:
        keep.append(block)
    parts = []
    for b in keep:
        m = re.match(r"diff --git a/(\S+) b/(\S+)", b[0])
        target = m.group(2) if m else ""
        if TEST_RE.search(target) or target in ("pytest.ini", "setup.cfg", "tox.ini", "pyproject.toml"):
            continue
        parts.append("".join(b))
    return "".join(parts)


def changed_files(diff):
    return sorted(set(re.findall(r"^diff --git a/\S+ b/(\S+)$", diff, re.M)))


def norm_diff(diff):
    """Signature used to detect engineers that made the same change."""
    lines = [ln[0] + re.sub(r"\s+", "", ln[1:]) for ln in diff.splitlines()
             if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    return "\n".join(l for l in lines if len(l) > 1)


def related_tests(ws, files, limit=2):
    """Existing test files closest to the changed modules (by name), at most `limit`."""
    code, out = git(["ls-files", "*.py"], ws)
    tracked = out.split() if code == 0 else []
    tests = [t for t in tracked if TEST_RE.search(t) and not t.endswith("conftest.py")]
    found = []
    for f in files:
        stem = os.path.splitext(os.path.basename(f))[0]
        if stem == "__init__":
            stem = os.path.basename(os.path.dirname(f))
        names = {"test_%s.py" % stem, "%s_test.py" % stem, "tests_%s.py" % stem}
        hits = [t for t in tests if os.path.basename(t) in names]
        hits.sort(key=lambda t: (len(os.path.commonprefix([t, f])) * -1, len(t)))
        for h in hits:
            if h not in found:
                found.append(h)
    return found[:limit]


def repro_scripts(ws):
    d = os.path.join(ws, ".wt", "repro")
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".py"))


def run_repro(script, cwd, timeout=30):
    """Run a reproduction script with the candidate copy first on sys.path."""
    code = ("import os, runpy, sys; sys.path.insert(0, os.getcwd()); "
            "runpy.run_path(%r, run_name='__main__')" % script)
    env = dict(os.environ)
    env["PYTHONPATH"] = cwd + os.pathsep + os.path.join(cwd, "src")
    rc, out = run([sys.executable, "-c", code], cwd, timeout, env=env)
    return rc == 0, out


def broken_collection(out):
    """True when pytest could not even import the tests (the change broke an import or the syntax)."""
    return bool(re.search(r"ERROR collecting|ImportError while importing|SyntaxError|errors? during collection", out))


def run_tests(test_files, cwd, timeout=60):
    """Run test files; return (passed, failed, output)."""
    if not test_files:
        return 0, 0, ""
    env = dict(os.environ)
    env["PYTHONPATH"] = cwd + os.pathsep + os.path.join(cwd, "src")
    rc, out = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header", *test_files],
                  cwd, timeout, env=env)
    passed = sum(int(n) for n in re.findall(r"(\d+) passed", out[-2000:]))
    failed = sum(int(n) for n in re.findall(r"(\d+) (?:failed|error)", out[-2000:]))
    if rc == 124 or (rc != 0 and not failed):
        failed = max(failed, 1)
    return passed, failed, out


def tail(text, n=900):
    text = text.strip()
    return text if len(text) <= n else "..." + text[-n:]


BS = chr(92)  # one backslash
_ESC = re.compile(re.escape(BS) + "(n|t|\"|'|" + re.escape(BS) + ")")
_ESC_MAP = {"n": "\n", "t": "\t", '"': '"', "'": "'", BS: BS}


def _syntax_error_line(src, path):
    """None if the source compiles, else the line number of the error (0 if unknown)."""
    try:
        compile(src, path, "exec")
        return None
    except SyntaxError as e:
        return e.lineno or 0
    except ValueError:
        return 0


def repair_escapes(d, files):
    """Undo a known edit_file failure: a multi-line replacement saved as ONE line with literal backslash-n sequences
    (and escaped quotes), so the file no longer compiles. Only lines that are not in HEAD and contain at least two
    literal backslash-n are touched, one at a time starting at the reported error, and the file is rewritten only if
    it then compiles. Returns the repaired files."""
    fixed = []
    for f in files:
        p = os.path.join(d, f)
        if not f.endswith(".py") or not os.path.isfile(p):
            continue
        try:
            src = open(p, encoding="utf-8", newline="").read()  # keep the line endings
        except (OSError, UnicodeDecodeError):
            continue
        err = _syntax_error_line(src, p)
        if err is None:
            continue
        code, head = git(["show", "HEAD:" + f], d)
        head_lines = set(head.splitlines()) if code == 0 else set()
        lines = src.split("\n")
        todo = [i for i, ln in enumerate(lines) if ln.count(BS + "n") >= 2 and ln not in head_lines]
        for _ in range(10):
            if err is None or not todo:
                break
            i = min(todo, key=lambda k: (k > err - 1, abs(k - (err - 1))))  # the error line or the closest above it
            todo.remove(i)
            lines[i] = _ESC.sub(lambda m: _ESC_MAP[m.group(1)], lines[i])
            err = _syntax_error_line("\n".join(lines), p)
        if err is None:
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write("\n".join(lines))
            fixed.append(f)
    return fixed
