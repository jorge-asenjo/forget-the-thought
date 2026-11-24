"""Builds the released data from the raw runs in ../gemma-4-developer-agent (read only).

Usage: python analysis/release.py  ->  data/, agents/

What it writes (details in data/README.md):
- data/runs/<key>/task_results.jsonl  per-task outcomes, every run;
- data/runs/<key>/traces.jsonl.gz     redacted ATIF traces, one per line, runs on the 49 capirca/mobly tasks;
- data/calls.csv.gz                   per-call metrics, every run;
- data/tasks.jsonl                    the 49 tasks: repository, fix commit and problem statement;
- agents/<agent>/                     configs and prompts of the agents in the paper.

Redaction: the competition harness's task template, system prompt and nudges are cut from the traces, and runs on
competition tasks (dev-32) keep no text at all, only numbers and hashes. The script fails if anything that looks like
a local path, a credential or harness text is left in the output.
"""

from __future__ import annotations

import ast
import copy
import csv
import gzip
import io
import json
import re
import shutil
import sys

import traces
from traces import RUN_INFO, ROOT

SRC = ROOT.parent / "gemma-4-developer-agent"
DATA = ROOT / "data"

# Runs on the competition's public tasks: only per-call metrics and per-task outcomes are released.
METRICS_ONLY = {"base-dev32"}

# Single-agent runs: the agent config whose system prompt the trace started with.
SYSTEM_PROMPT = {
    "base-kept-1nov": "thoughts-kept", "base-kept": "thoughts-kept", "base-stripped": "thoughts-stripped",
    "base-off": "thoughts-off", "base-last1": "thoughts-last1", "base-placeholder": "thoughts-placeholder",
    "base12-kept": "thoughts-kept-12b", "base12-stripped": "thoughts-stripped-12b",
}
AGENTS = ["thoughts-kept", "thoughts-stripped", "thoughts-off", "thoughts-last1", "thoughts-placeholder",
          "thoughts-kept-12b", "thoughts-stripped-12b", "parallel-v4", "parallel-v5"]

STATEMENT = re.compile(r"Problem Statement:\n(.*?)\n\n## Task Budget", re.S)

PRIVATE = re.compile("|".join([
    r"jorge", r"asenjo", r"gravitas", r"[A-Za-z]:\\\\?Users", r"/Users/\w", r"/home/(?!user\b)\w",
    r"kaggle\.json", r"KAGGLE_(?:KEY|USERNAME)", r"hf_[A-Za-z0-9]{20,}", r"sk-[A-Za-z0-9_-]{20,}",
    r"gh[pousr]_[A-Za-z0-9]{20,}", r"Bearer [A-Za-z0-9._-]{10,}", r"@gmail\.com",
    r"/kaggle/input/gemma-4-developer-agent",
]), re.I)
# harness text that must not survive the redaction (the system prompt is released on purpose, in agents/)
HARNESS = re.compile("|".join([
    r"You are evaluating a software engineering task", r"## Task Budget", r"Execution Environment Rules",
    r"You are an autonomous software engineer", r"Your previous response reached the token limit",
]))

CALL_FIELDS = ["run", "policy", "task", "role", "call", "prompt_tokens", "completion_tokens", "tool_calls",
               "reasoning_est", "bare", "exact_repeats", "sterile_repeats", "message_chars", "placeholder_thought",
               "elapsed_s", "trace_overflow", "call_keys", "obs_digest"]


def gz_write(path, text: str) -> None:
    """Deterministic gzip (no name, no timestamp), so an unchanged rebuild leaves git clean."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as fh:
        fh.write(text.encode("utf-8"))


def redact(key: str, trace: dict) -> dict:
    t = copy.deepcopy(trace)
    for s in t["steps"]:
        kind = (s.get("extra") or {}).get("event_type")
        if s.get("source") == "user":
            m = STATEMENT.search(s.get("message") or "")
            if not m:
                raise SystemExit(f"{key}: task message without a problem statement")
            s["message"] = m.group(1).strip()
            s.setdefault("extra", {})["redacted"] = "task template of the competition harness removed; problem statement kept"
        elif s.get("source") == "system" and s.get("message"):
            if kind == "system_instruction":
                s["message"] = f"[system prompt: agents/{SYSTEM_PROMPT[key]}/prompts/system.md]"
            else:
                s["message"] = f"[{kind or 'harness message'} removed]"
            s.setdefault("extra", {})["redacted"] = "harness text removed"
    return t


def write_runs() -> None:
    for key, info in RUN_INFO.items():
        src = traces.RUNS / info["path"]
        out = DATA / "runs" / key
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / "task_results.jsonl", out / "task_results.jsonl")
        if key in METRICS_ONLY:
            (out / "traces.jsonl.gz").unlink(missing_ok=True)
            continue
        lines = [json.dumps({"task": task, "trace": redact(key, t)}, ensure_ascii=False)
                 for task, t in traces.traces(key)]
        gz_write(out / "traces.jsonl.gz", "\n".join(lines) + "\n")


def write_calls() -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CALL_FIELDS, lineterminator="\n")
    w.writeheader()
    for key, info in RUN_INFO.items():
        for s in traces.sessions(key):
            for i, c in enumerate(s["calls"]):
                w.writerow({
                    "run": key, "policy": info["policy"], "task": s["task"], "role": s["role"], "call": i + 1,
                    "prompt_tokens": c["prompt"], "completion_tokens": c["completion"], "tool_calls": len(c["keys"]),
                    "reasoning_est": c["reasoning_est"], "bare": int(c["bare"]),
                    "exact_repeats": sum(c["repeat_flags"]), "sterile_repeats": sum(c["sterile_flags"]),
                    "message_chars": c["visible_chars"],
                    "placeholder_thought": int(c["message"].strip() == traces.PLACEHOLDER),
                    "elapsed_s": "" if c["elapsed"] is None else c["elapsed"],
                    "trace_overflow": s["trace_overflow"],
                    "call_keys": " ".join(traces.digest(k) for k in c["keys"]), "obs_digest": c["obs"],
                })
    gz_write(DATA / "calls.csv.gz", buf.getvalue())


def write_tasks() -> None:
    ids = {i for k in RUN_INFO if k not in METRICS_ONLY for i in traces.load_results(k)}
    rows = []
    for line in (SRC / "bench" / "google.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r["instance_id"] in ids:
            rows.append({f: r[f] for f in ("instance_id", "repo", "fix_commit", "created_at", "problem_statement")})
    if len(rows) != len(ids):
        raise SystemExit(f"tasks: {len(rows)} found for {len(ids)} ids")
    (DATA / "tasks.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                      encoding="utf-8", newline="\n")


def write_agents() -> None:
    for a in AGENTS:
        dst = ROOT / "agents" / a
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(SRC / "agents" / a, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def same_code(a, b) -> bool:
    """Same program once docstrings are dropped (the released patch has English docs)."""
    def strip(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                    and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
                node.body = body[1:]
        return ast.dump(tree)
    return strip(a) == strip(b)


def scan() -> int:
    bad = 0
    for p in [*DATA.rglob("*"), *(ROOT / "agents").rglob("*")]:
        if not p.is_file() or p.name == "README.md":
            continue
        text = gzip.open(p, "rt", encoding="utf-8").read() if p.suffix == ".gz" else p.read_text(encoding="utf-8")
        found = [*PRIVATE.finditer(text), *(HARNESS.finditer(text) if DATA in p.parents else [])]
        for m in found:
            bad += 1
            print(f"  FORBIDDEN {p.relative_to(ROOT)}: {text[max(0, m.start() - 60):m.end() + 60]!r}")
    return bad


def check() -> int:
    """The released data must give the same per-call flags as the raw traces."""
    raw = {k: traces.sessions(k) for k in RUN_INFO}
    traces.SOURCE, traces._CACHE = "released", {}
    diff = 0
    for k in RUN_INFO:
        rel = traces.sessions(k)
        a = [(s["task"], s["role"], s["trace_overflow"],
              [(c["completion"], c["prompt"], c["reasoning_est"], c["visible_chars"], c["bare"], c["repeat_flags"],
                c["sterile_flags"]) for c in s["calls"]]) for s in raw[k]]
        b = [(s["task"], s["role"], s["trace_overflow"],
              [(c["completion"], c["prompt"], c["reasoning_est"], c["visible_chars"], c["bare"], c["repeat_flags"],
                c["sterile_flags"]) for c in s["calls"]]) for s in rel]
        if a != b:
            diff += 1
            print(f"  MISMATCH {k}")
    traces.SOURCE, traces._CACHE = "raw", {}
    return diff


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    traces.SOURCE = "raw"
    missing = [k for k in RUN_INFO if not (traces.result_dir(k) / "task_results.jsonl").exists()]
    if missing:
        raise SystemExit(f"raw runs not found: {missing}")
    write_runs()
    write_calls()
    write_tasks()
    write_agents()
    patch_ok = same_code(SRC / "tools" / "g4da_history.py", ROOT / "tools" / "g4da_history.py")
    bad, diff = scan(), check()
    size = sum(p.stat().st_size for p in [*DATA.rglob("*"), *(ROOT / "agents").rglob("*")] if p.is_file())
    print(f"data/ + agents/: {size / 1e6:.1f} MB; history patch same code: {patch_ok}; "
          f"forbidden matches: {bad}; runs that differ from raw: {diff}")
    if bad or diff or not patch_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
